from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import editor
import server
import pc


def profiles():
    return [dict(id='p1', name='Home', default=True, showName=True, iconScale=100,
                 albumId='time_image_10', player='SONOS', homeData=[dict(id='clock', type='TIME', name='Clock', iconScale=100)],
                 module=[dict(serialNo='0000019F2B129C2C', productId='DOT_KEY', config=[dict(keyCode=2, singleClick=dict(actions=[dict(type='ACTIVITY', values=[dict(id='1',value='com.app')])]))])])]


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        screensaver = patch.object(editor.core_screensaver, 'reconcile')
        screensaver.start()
        self.addCleanup(screensaver.stop)
        notifications = patch.object(editor.core_notifications, 'provision')
        self.notifications = notifications.start()
        self.addCleanup(notifications.stop)
        self.patch=patch.object(server,'DATA_DIR',Path(self.folder.name));self.patch.start();self.addCleanup(self.patch.stop)
        self.snapshot=dict(target='10.10.0.181:5555',device_id='core1',profiles=profiles(),backup='a'*64+'.xml')
        self.conn=patch.dict(server.connection,dict(target=self.snapshot['target'],snapshot=self.snapshot));self.conn.start();self.addCleanup(self.conn.stop)
        self.client=server.app.test_client();self.headers={'Host':'127.0.0.1:8741','X-Studio-Token':server.SESSION_TOKEN}
        self.draft=self.client.get('/api/editor',headers=self.headers).json['draft']
        self.wake=patch.object(editor,'wake_for_deploy');self.wake_mock=self.wake.start();self.addCleanup(self.wake.stop)
        home = patch.object(editor,'home_visible',return_value=True)
        self.visible = home.start()
        self.addCleanup(home.stop)
        for method in ('prepare','configure'):
            patcher=patch.object(server.native_widgets,method);patcher.start();self.addCleanup(patcher.stop)

    def post(self,path,body=None):
        return self.client.post(path,headers=self.headers,json=body or dict(device_id='core1',revision=self.draft['revision']))

    def save(self,rows):
        return self.post('/api/editor/draft',dict(device_id='core1',revision=self.draft['revision'],profiles=rows))

    def test_interrupted_vivo_batch_retries_only_the_unconfirmed_cube_before_apps(self):
        from contextlib import ExitStack
        import vivo
        first, second = '0000000000ABCDEF', '0000000000FEDCBA'
        serials = (first, second)
        self.snapshot['profiles'][0]['module'] = [
            dict(serialNo=s, productId='VIVO_CUBE', config=[]) for s in serials]
        self.snapshot['hardware'] = dict(devices=[dict(serial=s, type='VIVO_CUBE', online=True) for s in serials])
        self.draft = editor.fresh_draft(self.snapshot)
        path = editor.draft_path(server, 'core1')
        editor.atomic_json(path, self.draft)
        config = dict(canGateway=dict(endpoints=[
            dict(serialNumber=s, productId='VIVO_CUBE', extraConfig=dict(dataConfig=vivo.configuration(101))) for s in serials]))
        prefs = json.dumps(dict(configuration=config, profiles=self.snapshot['profiles'])).encode()
        cache, events = {}, []
        def adb(*args, **kwargs):
            if args[-1] == server.PREFERENCES:
                return prefs
            for serial, package in cache.items():
                if serial.lower()+'.tgz' in args[-1]:
                    return package if kwargs.get('binary') else str(len(package))
            return '0'
        def send(srv, target, serial, raw, stage):
            events.append(serial)
            # Core stores the file before asking the Cube to confirm it.
            cache[serial] = raw
            if serial == second and events.count(second) == 1:
                raise editor.EditError('write timeout')
        with ExitStack() as stack:
            def mock(obj, method, **kw):
                return stack.enter_context(patch.object(obj, method, **kw))
            mock(server, 'read_snapshot', return_value=self.snapshot)
            mock(server, 'adb', side_effect=adb)
            mock(server, 'parse_profiles', side_effect=json.loads)
            mock(server.module_discovery, 'stop', return_value=True)
            mock(editor, 'open_home', return_value=True)
            mock(vivo, 'upload', side_effect=send)
            mock(server.store, 'deploy_dependencies', side_effect=lambda *a, **k: events.append('apps'))
            mock(editor.app_settings, 'deployment_values', return_value={'app': {}})
            mock(editor.app_settings, 'deploy', side_effect=lambda *a: events.append('settings'))
            mock(editor.bridge, 'request', side_effect=lambda *a: events.append('layout'))
            result = self.post('/api/editor/deploy')
            self.assertEqual(result.status_code, 400, result.json)
            self.assertEqual(result.json['error'], 'write timeout')
            self.assertNotIn('layout', events)
            self.assertEqual(set(cache), set(serials))
            result = self.post('/api/editor/deploy')
            self.assertEqual(result.status_code, 200, result.json)
            self.assertEqual(events, [first, second, second, 'apps', 'settings', 'layout'])
            self.assertNotIn('in_progress', json.loads(path.with_suffix('.deployed.json').read_bytes()))

    def test_incremental_deploy_settings_layout_and_package(self):
        from contextlib import ExitStack
        from test_app_settings_contract import schema
        package = 'dk.test.clock'
        other = 'dk.test.other'
        def record(key):
            return dict(id=key, name=key, type='corebar-app', version='1', settings=schema(),
                        android=dict(packageId=key), artifact=dict(sha256='a'*64))
        records = {key: record(key) for key in (package, other)}
        initial = dict(self.draft, background_apps=[dict(id=key, name=key) for key in records],
                       app_settings={key: editor.app_settings.validate_values(schema(), {}) for key in records})
        path = editor.draft_path(server, 'core1')
        editor.atomic_json(path, initial)
        with ExitStack() as stack:
            def mock(obj, method, **kw):
                return stack.enter_context(patch.object(obj, method, **kw))
            mock(server.store, 'records', return_value=records)
            mock(server.store, 'dependencies', return_value=records)
            deps = mock(server.store, 'deploy_dependencies', return_value=None)
            mock(server, 'adb', return_value='boot1')
            mock(editor.core_notifications, 'installed_digest', return_value='a'*64)
            mock(server, 'read_snapshot', side_effect=lambda target: server.connection['snapshot'])
            parsed = mock(server, 'parse_profiles', return_value={'profiles': initial['profiles']})
            home = mock(editor, 'open_home', return_value=True)
            send = mock(editor.bridge, 'request')
            apply = mock(editor.app_settings, 'exchange')
            def deploy():
                result = self.post('/api/editor/deploy')
                self.assertEqual(result.status_code, 200, result.json)
                self.draft = result.json['draft']
            deploy()
            self.assertEqual(deps.call_count, 1)
            send.assert_called_once()
            for action in (apply, deps, home, send, self.wake_mock):
                action.reset_mock()
            self.draft['app_settings'][package]['delay'] = 2000
            editor.atomic_json(path, self.draft)
            deploy()
            self.assertEqual(apply.call_args.args[1], package)
            self.assertEqual(apply.call_args.args[3]['delay'], 2000)
            apply.assert_called_once()
            for action in (deps, home, send, self.wake_mock):
                action.assert_not_called()
            apply.reset_mock()
            deploy()
            apply.assert_not_called()
            self.draft['profiles'][0]['name'] = 'Updated layout'
            parsed.return_value = {'profiles': self.draft['profiles']}
            editor.atomic_json(path, self.draft)
            deploy()
            send.assert_called_once()
            home.assert_called_once()
            deps.assert_not_called()
            apply.assert_not_called()
            records[package]['version'] = '2'
            deploy()
            self.assertEqual(deps.call_args.kwargs['only_packages'], {package})
            send.assert_called_once()
            home.assert_called_once()

    def test_profile_deletion_survives_save_and_deploy(self):
        previous = self.draft['profiles'][0]
        replacement = dict(previous, id='studio_profile_'+'c'*32, name='New default')
        rows = [replacement]
        self.assertEqual(self.save(rows).status_code, 400)
        result = self.post('/api/editor/draft', dict(device_id='core1', revision=self.draft['revision'],
                                                    profiles=rows, removed_profile_ids=[previous['id']]))
        self.assertEqual(result.status_code, 200, result.json)
        self.draft = result.json['draft']
        self.draft = self.save(rows).json['draft']
        with patch.object(server, 'read_snapshot', return_value=self.snapshot), patch.object(editor.bridge, 'request') as send, patch.object(server, 'adb', return_value='boot1'), patch.object(server, 'parse_profiles', return_value={'profiles': rows}):
            result = self.post('/api/editor/deploy')
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(send.call_args.args[4], editor.to_wire(rows))
        self.assertEqual(result.json['snapshot']['profiles'], rows)

    def test_create_profile_save_deploy_and_restore(self):
        original = profiles()
        created = dict(id='studio_profile_'+'a'*32, name='Work', default=False,
                       showName=True, iconScale=100, homeData=[], module=[])
        rows = [*original, created]
        self.assertEqual(self.save([created, *original]).status_code, 400)
        self.assertEqual(self.save([*original, dict(created, id='p1')]).status_code, 400)
        self.assertEqual(self.save([*original, dict(created, id='foreign')]).status_code, 400)
        with patch.object(server, 'adb') as adb:
            result = self.save(rows)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(self.client.get('/api/editor', headers=self.headers).json['draft']['profiles'], rows)
            adb.assert_not_called()
        self.draft = result.json['draft']
        with patch.object(server, 'read_snapshot', return_value=self.snapshot), \
                patch.object(editor.bridge, 'request') as bridge, patch.object(server, 'adb', return_value=b'x'), \
                patch.object(server, 'parse_profiles', return_value={'profiles': rows}):
            result = self.post('/api/editor/deploy')
            self.assertEqual(result.status_code, 200, result.json)
            self.assertEqual(bridge.call_args.args[4], editor.to_wire(rows))
            self.notifications.assert_called_once_with(server, self.snapshot['target'])
        self.draft = result.json['draft']
        self.assertEqual(self.save(original).status_code, 400)
        with patch.object(server, 'read_snapshot', return_value=result.json['snapshot']):
            restored = self.post('/api/editor/restore-draft')
        self.assertEqual(restored.status_code, 200, restored.json)
        self.assertEqual(restored.json['draft']['profiles'], original)
        self.draft = restored.json['draft']
        self.assertEqual(self.save(original).status_code, 200)

    def test_rejected_overlay_cannot_be_saved_or_redeployed(self):
        rows=profiles()
        rows[0]['homeData'].append(dict(id='legacy_gpu', type='PC_CONTROL',
            param=dict(payload=dict(action='studioMetric', params=dict(metric='gpu')))))
        response=self.save(rows)
        self.assertEqual(response.status_code,400)
        self.assertIn('overlay widgets are no longer supported', response.json['error'])
        self.draft['profiles']=rows
        editor.atomic_json(editor.draft_path(server, 'core1'), self.draft)
        with patch.object(server, 'adb') as adb, patch.object(editor.bridge, 'request') as send:
            response=self.post('/api/editor/deploy')
            self.assertEqual(response.status_code,400)
            adb.assert_not_called()
            send.assert_not_called()

    def test_draft_is_persistent_and_does_not_write_device(self):
        rows=profiles();rows[0]['name']='Work'
        with patch.object(server,'adb') as adb:
            response=self.save(rows)
            self.assertEqual(response.status_code,200)
            self.assertEqual(self.client.get('/api/editor',headers=self.headers).json['draft']['profiles'],rows)
            adb.assert_not_called()
        self.assertEqual(self.snapshot['profiles'][0]['name'],'Home')

    def test_widget_sizes_persist_through_draft_deploy_and_reset(self):
        rows = profiles()
        key = 'studio_native_' + 'a' * 32
        rows[0]['homeData'].append(dict(id=key, type='PC_CONTROL', name='Store Clock', param=dict(
            payload=dict(action='studioNative', params=dict(kind='clock', accent='#94d9bb')))))
        sizes = {'p1': dict(small=[key], positions={'clock': [0, 0], key: [6, 1]})}
        saved = self.post('/api/editor/draft', dict(device_id='core1', revision=self.draft['revision'],
                                                  profiles=rows, compact_profiles=sizes))
        self.assertEqual(saved.status_code, 200)
        self.draft = saved.json['draft']
        self.assertEqual(self.draft['compact_profiles'], sizes)
        self.assertEqual(editor.saved_compact_profiles(server, self.snapshot), {})
        with patch.object(server, 'read_snapshot', return_value=self.snapshot), \
                patch.object(editor.bridge, 'request') as send, patch.object(server, 'adb', return_value='Status: ok'), \
                patch.object(server, 'parse_profiles', return_value={'profiles': rows}), \
                patch.object(server.native_widgets.ready, 'wait'):
            deployed = self.post('/api/editor/deploy')
        self.assertEqual(deployed.status_code, 200)
        status_url = '/api/editor/deploy-status'
        self.assertFalse(deployed.json['widgets_ready'])
        self.assertEqual(self.client.get(status_url, headers=self.headers).json['state'], 'widgets_pending')
        with patch.object(server.native_widgets, 'device_id', 'core1'), patch.object(server.native_widgets.ready, 'is_set', return_value=True):
            self.assertEqual(self.client.get(status_url, headers=self.headers).json['state'], 'done')
        self.assertEqual(send.call_args.args[-1], editor.to_wire(rows))
        self.assertEqual(editor.saved_compact_profiles(server, deployed.json['snapshot']), sizes)
        server.native_widgets.configure.assert_called_once_with(rows, self.snapshot['target'], sizes)
        self.draft = deployed.json['draft']
        with patch.object(server, 'read_snapshot', return_value=deployed.json['snapshot']):
            self.assertEqual(self.post('/api/editor/reset').json['draft']['compact_profiles'], sizes)

    def test_widget_sizes_respect_store_package_declarations(self):
        rows = profiles()
        key = 'studio_native_' + 'b' * 32
        rows[0]['homeData'].append(dict(id=key, type='PC_CONTROL', name='Store Clock', param=dict(
            payload=dict(action='studioNative', params=dict(kind='clock', accent='#94d9bb', packageId='studio.clock', widgetKey='clock')))))
        records = {'studio.clock:pc': dict(id='studio.clock', widgets=[dict(id='clock', sizes=['small'])])}
        with self.assertRaisesRegex(editor.EditError, 'does not support the large size'):
            editor.validate_compact_profiles({}, rows, records)
        self.assertEqual(editor.validate_compact_profiles({'p1': [key]}, rows, records), {'p1': [key]})
        with self.assertRaisesRegex(editor.EditError, 'does not support the small size'):
            editor.validate_compact_profiles({'p1': ['clock', key]}, rows, records)

    def test_empty_split_slots_survive_save_without_enabling_core_runtime(self):
        splits = {'p1': dict(small=[], positions={}, splits=[4, 8])}
        response = self.post('/api/editor/draft', dict(device_id='core1', revision=self.draft['revision'],
                                                      profiles=profiles(), compact_profiles=splits))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/api/editor', headers=self.headers).json['draft']['compact_profiles'], splits)
        editor.atomic_json(editor.compact_profiles_path(server, 'core1'), splits)
        self.assertEqual(editor.saved_compact_profiles(server, self.snapshot), splits)
        self.assertEqual(editor.core_widget_layouts(splits), {})
        invalid = {'p1': dict(small=[], positions={}, splits=[4, 5])}
        with self.assertRaisesRegex(editor.EditError, 'separate positions'):
            editor.validate_compact_profiles(invalid, profiles())

    def test_stale_draft_and_wrong_device_rejected(self):
        self.assertEqual(self.save(profiles()).status_code,200)
        self.assertEqual(self.save(profiles()).status_code,409)
        self.assertEqual(self.post('/api/editor/deploy',dict(device_id='other',revision=self.draft['revision'])).status_code,409)

    def test_validation_preserves_module_slots(self):
        for change in [lambda p:p[0].update(module=[]),lambda p:p[0]['module'][0].update(config=[]),lambda p:p[0].update(default=False),lambda p:p[0]['homeData'].append(p[0]['homeData'][0])]:
            rows=profiles();change(rows)
            self.assertEqual(self.save(rows).status_code,400)
        rows=profiles();rows[0]['module'][0]['config'][0]['singleClick']['actions']=[]
        self.assertEqual(self.save(rows).status_code,200)

    def test_unfinished_shortcut_can_be_saved_but_not_deployed(self):
        rows=profiles();rows[0]['homeData'].append(dict(id='studio_test',type='PC_CONTROL',name='Open website',_pcPending=True,param=dict(payload=dict(action='studioAction',params=dict(id='',kind='url')))))
        response=self.save(rows);self.assertEqual(response.status_code,200);self.draft=response.json['draft']
        with patch.object(server,'read_snapshot') as read,patch.object(editor.bridge,'request') as bridge:
            response=self.post('/api/editor/deploy')
            self.assertEqual(response.status_code,400);self.assertIn('Apply settings',response.json['error'])
            read.assert_not_called();bridge.assert_not_called();self.wake_mock.assert_not_called()
        rows[0]['homeData'][-1]['_pcPending']='invalid'
        self.assertEqual(self.save(rows).status_code,400)

    def test_changed_core_requires_confirmation_before_write(self):
        latest=deepcopy(self.snapshot);latest['profiles'][0]['name']='Changed elsewhere'
        with patch.object(server,'read_snapshot',return_value=latest),patch.object(editor.bridge,'request') as bridge:
            response=self.post('/api/editor/deploy')
            self.assertEqual(response.status_code,409)
            self.assertEqual(response.json['core_profile_hash'], editor.digest(latest['profiles']))
            bridge.assert_not_called()

    def test_confirmed_deploy_replaces_factory_profiles_and_keeps_them_for_restore(self):
        factory = [dict(profiles()[0], id='factory-stock', name='Factory stock', module=[])]
        latest = dict(self.snapshot, profiles=factory)
        request = dict(device_id='core1', revision=self.draft['revision'], overwrite_core_hash=editor.digest(factory))

        def send(*args):
            path = editor.draft_path(server, 'core1').with_suffix('.rollback.json')
            self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['profiles'], factory)
            self.assertEqual(args[-1], editor.to_wire(profiles()))

        with patch.object(server, 'read_snapshot', return_value=latest), \
                patch.object(editor.bridge, 'request', side_effect=send) as bridge, \
                patch.object(server, 'adb', return_value=b'x'), \
                patch.object(server, 'parse_profiles', side_effect=[{'profiles':factory}, {'profiles':profiles()}]):
            response = self.post('/api/editor/deploy', request)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertTrue(response.json['acknowledged'])
        bridge.assert_called_once()
        self.draft = response.json['draft']
        with patch.object(server, 'read_snapshot', return_value=response.json['snapshot']):
            restored = self.post('/api/editor/restore-draft')
        self.assertEqual(restored.status_code, 200, restored.json)
        self.assertEqual(restored.json['draft']['profiles'], factory)
        self.draft = restored.json['draft']
        self.assertEqual(self.save(factory).status_code, 200)

    def test_overwrite_reprompts_if_core_changes_after_confirmation(self):
        factory = [dict(profiles()[0], name='Factory stock')]
        newer = [dict(factory[0], name='Changed again')]
        latest = dict(self.snapshot, profiles=factory)
        request = dict(device_id='core1', revision=self.draft['revision'], overwrite_core_hash=editor.digest(factory))
        with patch.object(server, 'read_snapshot', return_value=latest), \
                patch.object(editor.bridge, 'request') as send, patch.object(server, 'adb', return_value=b'x'), \
                patch.object(server, 'parse_profiles', return_value={'profiles':newer}):
            response = self.post('/api/editor/deploy', request)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json['core_profile_hash'], editor.digest(newer))
        send.assert_not_called()

    def test_backup_precedes_write_and_readback(self):
        order=[]
        self.wake_mock.side_effect=lambda *_:order.append('wake')
        def send(*args):
            self.assertTrue(editor.draft_path(server,'core1').with_suffix('.rollback.json').exists())
            order.append('write')
        with patch.object(server,'read_snapshot',side_effect=lambda _:order.append('backup') or self.snapshot),patch.object(editor.bridge,'request',side_effect=send),patch.object(server,'adb',return_value=b'x'),patch.object(server,'parse_profiles',return_value={'profiles':profiles()}):
            response=self.post('/api/editor/deploy')
        self.assertEqual(response.status_code,200)
        self.assertEqual(order,['backup','wake','write'])

    def test_late_home_crash_reopens_without_resending_layout(self):
        self.visible.side_effect = [True, False, True, True]
        with patch.object(server,'read_snapshot',return_value=self.snapshot), patch.object(editor.bridge,'request') as write, patch.object(server,'adb',return_value=b'x') as adb, patch.object(server,'parse_profiles',return_value={'profiles':profiles()}):
            result = self.post('/api/editor/deploy')
        self.assertTrue(result.json['activated'])
        starts = [call.args for call in adb.call_args_list if 'start' in call.args]
        self.assertEqual(len(starts), 2)
        self.assertIn('-S', starts[0])
        self.assertNotIn('-S', starts[1])
        write.assert_called_once()

    def test_missing_home_preserves_verified_layout_with_partial_status(self):
        self.visible.return_value = False
        with patch.object(editor.time,'sleep'), patch.object(server,'read_snapshot',return_value=self.snapshot), patch.object(editor.bridge,'request') as write, patch.object(server,'adb',return_value=b'x'), patch.object(server,'parse_profiles',return_value={'profiles':profiles()}):
            result = self.post('/api/editor/deploy')
        self.assertFalse(result.json['activated'])
        self.assertEqual(result.json['draft']['profiles'], profiles())
        write.assert_called_once()

    def test_progress_can_be_read_while_deploy_holds_device_lock(self):
        def waking(*args):
            status=self.client.get('/api/editor/deploy-status',headers=self.headers)
            self.assertEqual(status.status_code,200)
            self.assertEqual(status.json['request_id'],'test-progress')
            self.assertEqual(status.json['state'],'running')
            self.assertIn('Waking Core',status.json['message'])
        self.wake_mock.side_effect=waking
        with patch.object(server,'read_snapshot',return_value=self.snapshot),patch.object(editor.bridge,'request'),patch.object(server,'adb',return_value=b'x'),patch.object(server,'parse_profiles',return_value={'profiles':profiles()}):
            result=self.post('/api/editor/deploy',dict(device_id='core1',revision=self.draft['revision'],request_id='test-progress'))
        self.assertEqual(result.status_code,200)
        self.assertEqual(self.client.get('/api/editor/deploy-status',headers=self.headers).json['state'],'done')

    def test_wake_failure_aborts_before_prepare_and_write(self):
        self.wake_mock.side_effect=server.DeviceError('Core did not leave standby. No settings were sent.')
        with patch.object(server,'read_snapshot',return_value=self.snapshot),patch.object(editor.bridge,'request') as bridge,patch.object(server.native_widgets,'prepare') as prepare:
            response=self.post('/api/editor/deploy')
        self.assertEqual(response.status_code,502)
        bridge.assert_not_called();prepare.assert_not_called()
        self.assertEqual(self.client.get('/api/editor',headers=self.headers).json['draft']['revision'],self.draft['revision'])

    def test_timeout_reads_back_without_resending(self):
        with patch.object(server,'read_snapshot',return_value=self.snapshot),patch.object(editor.bridge,'request',side_effect=TimeoutError) as bridge,patch.object(server,'adb',return_value=b'x'),patch.object(server,'parse_profiles',return_value={'profiles':profiles()}):
            response=self.post('/api/editor/deploy')
        self.assertEqual(response.status_code,200);self.assertFalse(response.json['acknowledged']);self.assertEqual(bridge.call_count,1)

    def test_missing_core_approval_stops_before_preparing_a_deploy(self):
        latest = dict(self.snapshot, hardware={'pairing_required': True})
        with patch.object(server, 'read_snapshot', return_value=latest), patch.object(editor.bridge, 'request') as send:
            response = self.post('/api/editor/deploy')
        self.assertEqual(response.status_code, 409)
        self.assertIn('Manage connection', response.json['error'])
        self.wake_mock.assert_not_called()
        self.notifications.assert_not_called()
        send.assert_not_called()

    def test_core_rejection_cannot_report_an_unchanged_draft_as_deployed(self):
        with patch.object(server, 'read_snapshot', return_value=self.snapshot), \
                patch.object(server, 'adb', return_value='boot1'), patch.object(editor.bridge, 'request', side_effect=editor.bridge.BridgeRejected), \
                patch.object(server, 'parse_profiles', return_value={'profiles': profiles()}) as readback:
            response = self.post('/api/editor/deploy')
        self.assertEqual(response.status_code, 502)
        self.assertIn('rejected the layout', response.json['error'])
        readback.assert_not_called()
        self.assertEqual(self.client.get('/api/editor', headers=self.headers).json['draft']['revision'], self.draft['revision'])

    def test_mismatch_preserves_draft_and_backup(self):
        with patch.object(server,'read_snapshot',return_value=self.snapshot),patch.object(editor.bridge,'request'),patch.object(server,'adb',return_value=b'x'),patch.object(server,'parse_profiles',return_value={'profiles':[]}),patch.object(editor.time,'sleep'),patch.object(server.store,'mark_deployed') as activated:
            self.assertEqual(self.post('/api/editor/deploy').status_code,502)
            activated.assert_not_called()
        self.assertTrue(editor.draft_path(server,'core1').with_suffix('.rollback.json').exists())
        self.assertEqual(self.client.get('/api/editor',headers=self.headers).json['draft']['revision'],self.draft['revision'])

    def test_wire_strips_type_selectors_and_maps_widgets(self):
        p=profiles();p[0]['homeData'][0]['@type']='not.trusted.Class'
        wire=editor.to_wire(p)
        self.assertNotIn('homeData',wire[0]);self.assertNotIn('@type',wire[0]['widget'][0]);self.assertEqual(wire[0]['module'],p[0]['module'])
        p[0]['player']='SPOTIFY'
        with self.assertRaises(editor.EditError):editor.to_wire(p)

    def test_readback_catches_lost_action_and_tolerates_runtime_defaults(self):
        p=profiles();actual=deepcopy(p);actual[0]['homeData'][0]['last']=True
        self.assertTrue(editor.matches(p,actual))
        actual[0]['module'][0]['config'][0]['singleClick']['actions']=[]
        self.assertFalse(editor.matches(p,actual))

    def test_restore_retains_empty_new_slots(self):
        current=profiles();current[0]['module'][0]['config'].append(dict(keyCode=3,singleClick=dict(actions=[dict(type='ACTIVITY')])) )
        restored=editor.retain_cleared_slots(profiles(),current)
        self.assertEqual(restored[0]['module'][0]['config'][1]['singleClick']['actions'],[])
        editor.validate(restored,current)

    def test_auth_still_required_for_writes(self):
        self.assertEqual(self.client.post('/api/editor/deploy',headers={'Host':'127.0.0.1:8741'},json={}).status_code,403)


class SequenceTests(unittest.TestCase):
    def test_trigger_executes_confirmed_local_plan_in_order_once(self):
        import sequences
        import threading
        import time
        from unittest.mock import Mock
        source = profiles()
        scene = next(sequences.scenes(source))
        scene['_studioSequence'] = True
        saved = dict(id='pc-id',kind='url',name='Website',target='https://example.org',device_id='device')
        pc_action = dict(type='PC_CONTROL',values=[dict(id='1',value=dict(output=10,payload=dict(action='studioAction',params=dict(id='pc-id'))))])
        scene['actions'][:0] = [pc_action,dict(type='STUDIO_DELAY',amount=0.025,unit='s')]
        with tempfile.TemporaryDirectory() as tmp, patch.object(server,'DATA_DIR',Path(tmp)), patch.dict(server.connection,target='target',snapshot=dict(device_id='device',profiles=source)):
            companion = pc.Companion(server)
            companion.target, companion.device_id = 'target','device'
            with patch.object(server,'companion',companion), patch.object(companion,'actions',return_value=[saved]):
                wire = sequences.compile_profiles(server,source,'device')
                rows = next(sequences.scenes(wire))['actions']
                self.assertEqual(len(rows),1)
                payload = sequences.control(rows[0])
                self.assertEqual(payload['action'],'studioSequence')
                self.assertEqual(sequences.expand(Path(tmp),'device',deepcopy(wire)),source)
                self.assertEqual(sequences.expand(Path(tmp),'other',deepcopy(wire)),wire)
                event=dict(act=1000000,id='one',data=dict(type='PC_CONTROL',payload=payload))
                submit=Mock(return_value=True)
                self.assertEqual(companion.handle(event,submit)['code'],200)
                companion.handle(event,submit)
                submit.assert_called_once()
                plan=submit.call_args.args[0]
                times=[]
                def adb(*args):
                    times.append(time.monotonic())
                    return 'device' if args[-1]=='ro.serialno' else 'Status: ok'
                with patch.object(server,'adb',side_effect=adb) as call, patch.object(companion,'execute_pc',side_effect=lambda action:times.append(time.monotonic())):
                    companion.execute_sequence(plan,threading.Event(),'target','device')
                    self.assertEqual(call.call_args.args[-1],'com.app')
                    self.assertGreaterEqual(times[1]-times[0],.024)
                    cancel=threading.Event()
                    t=threading.Thread(target=companion.execute_sequence,args=([('delay',60000),plan[-1]],cancel,'target','device'))
                    t.start();cancel.set();t.join(1)
                    self.assertFalse(t.is_alive())
                    self.assertEqual(call.call_count,2)

    def test_local_controls_round_trip_among_legacy_actions(self):
        import sequences
        from unittest.mock import Mock
        rows=profiles()
        scene=next(sequences.scenes(rows))
        scene['actions'] += [dict(type='STUDIO_WEBSITE',name='Docs',target='https://example.org'),
                             dict(type='STUDIO_MUSIC',destination='core',operation='previous')]
        with tempfile.TemporaryDirectory() as tmp, patch.object(server,'DATA_DIR',Path(tmp)):
            wire=sequences.compile_profiles(server,rows,'device')
            self.assertEqual(sequences.expand(Path(tmp),'device',deepcopy(wire)),rows)
            companion=pc.Companion(server)
            companion.device_id,companion.target='device','target'
            payload=sequences.control(next(sequences.scenes(wire))['actions'][-1])
            submit=Mock(return_value=True)
            with patch.dict(server.connection,target='target',snapshot=dict(device_id='device',profiles=rows)):
                companion.handle(dict(id='press',act=1000000,data=dict(type='PC_CONTROL',payload=payload)),submit)
                with patch.object(server,'adb',return_value='device') as adb:
                    companion.execute_sequence(submit.call_args.args[0],companion.stop,'target','device')
                    adb.assert_called_with('-s','target','shell','input','keyevent','KEYCODE_MEDIA_PREVIOUS')

    def test_delay_units_preserve_millisecond_precision(self):
        import sequences
        for amount,unit,ms in [(1,'ms',1),(1.001,'s',1001),(.5,'min',30000)]:
            self.assertEqual(sequences.duration(dict(amount=amount,unit=unit)),ms)
        for amount,unit in [(0,'ms'),(.5,'ms'),(-1,'s'),(1,'hours')]:
            with self.assertRaises(editor.EditError):sequences.duration(dict(amount=amount,unit=unit))


class PcTests(unittest.TestCase):
    def test_native_dial_get_and_set_volume(self):
        companion=pc.Companion(server)
        frame=dict(id='dial',act=1000000,data=dict(type='GET_VOLUME'))
        with patch.object(pc,'windows_volume',return_value=44) as volume:
            self.assertEqual(companion.handle(frame)['data']['payload'],44)
            volume.assert_called_once_with()
            frame['data']=dict(type='SET_VOLUME',payload=49)
            companion.handle(frame)
            volume.assert_called_with(49)
            frame['data']['payload']=120
            self.assertIsNone(companion.handle(frame))
            self.assertEqual(volume.call_count,2)

    def test_knob_migration_and_cleared_direction_readback(self):
        left=dict(productId='KNOB_KEY',config={d:dict(actions=[dict(type='STUDIO_VOLUME',destination='pc',operation=op)])
                                               for d,op in [('clockwise','up'),('counterclockwise','down')]})
        right=dict(productId='KNOB_KEY',config={})
        expected=[dict(module=[left,right])]
        editor.migrate_knob_turns(expected)
        native=dict(id='pc:volume',type='PC_VOLUME')
        self.assertEqual(left['config'],dict(clockwise=native,counterclockwise=native))
        actual=deepcopy(expected)
        actual[0]['module'][1]['config']['counterclockwise']=native
        self.assertFalse(editor.matches(expected,actual))
        actual[0]['module'][1]['config']['counterclockwise']={}
        self.assertTrue(editor.matches(expected,actual))

    def test_url_validation_rejects_commands_and_credentials(self):
        for url in ['file:///C:/x.exe','javascript:alert(1)','https://user:pass@example.com','https://example.com\nfoo']:
            with self.assertRaises(editor.EditError):pc.validate_action(dict(name='Test',kind='url',target=url))
        self.assertEqual(pc.validate_action(dict(name='Test',kind='url',target='https://example.com'))['target'],'https://example.com')

    def test_only_registered_device_actions_execute_once(self):
        companion=pc.Companion(server);companion.device_id='core1'
        action=dict(id='known',name='Website',kind='url',target='https://example.com',device_id='core1')
        frame=dict(id='push1',act=1000000,data=dict(type='PC_CONTROL',payload=dict(action='studioAction',params=dict(id='known'))))
        with patch.object(companion,'actions',return_value=[action]),patch.object(pc.webbrowser,'open',return_value=True) as launch:
            self.assertEqual(companion.handle(frame)['code'],200)
            companion.handle(frame);self.assertEqual(launch.call_count,1)
            companion.device_id='other';self.assertIsNone(companion.handle(frame))
            frame['data']['payload']['action']='startApp';self.assertIsNone(companion.handle(frame))

    def test_metrics_frame_shape_and_missing_sensor(self):
        companion=pc.Companion(server)
        with patch.object(companion.metrics,'sample',return_value={'cpu':37.6,'memory':50,'disks':[]}):
            response=companion.handle(dict(id='p',act=1000000,data=dict(type='CPU')))
            self.assertEqual(response['data'],dict(type='CPU',payload=38))
            self.assertIsNone(companion.handle(dict(id='p2',act=1000000,data=dict(type='STORAGE'))))


if __name__=='__main__':unittest.main()


class WakeDeployTests(unittest.TestCase):
    def test_wakes_sleeping_core_and_waits_for_display(self):
        states=['mWakefulness=Dozing\nDisplay Power: state=OFF','mWakefulness=Awake\nDisplay Power: state=OFF','mWakefulness=Awake\nDisplay Power: state=ON']
        with patch.object(server,'adb',side_effect=['']+states) as adb,patch.object(editor.time,'sleep') as sleep:
            editor.wake_for_deploy(server,'core')
        self.assertEqual(adb.call_args_list[0].args,('-s','core','shell','input','keyevent','224'))
        self.assertEqual(sleep.call_count,2)
    def test_already_awake_is_not_toggled_off(self):
        with patch.object(server,'adb',side_effect=['','mWakefulness=Awake\nDisplay Power: state=ON']) as adb,patch.object(editor.time,'sleep') as sleep:
            editor.wake_for_deploy(server,'core')
        self.assertEqual(adb.call_args_list[0].args[-1],'224');sleep.assert_not_called()
    def test_standby_timeout_and_adb_failure_are_explicit(self):
        with patch.object(server,'adb',return_value='mWakefulness=Dozing\nDisplay Power: state=OFF'),patch.object(editor.time,'sleep'):
            with self.assertRaisesRegex(server.DeviceError,'No settings were sent'):editor.wake_for_deploy(server,'core')
        with patch.object(server,'adb',side_effect=server.DeviceError('offline')):
            with self.assertRaisesRegex(server.DeviceError,'No settings were sent'):editor.wake_for_deploy(server,'core')
