"""Offline acceptance of progressive input/action/settings setup. No device writes."""
from contextlib import contextmanager, ExitStack
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright, expect
import server
from test_editor import profiles


class ActionWizardTests(unittest.TestCase):
    @contextmanager
    def workspace(self, pw, empty=False):
        data = profiles()
        legacy = dict(type='PC_VOLUME', name='Volume up', values=[dict(id='1', value='up')])
        data[0]['module'] += [
            dict(serialNo='0000000000000001', productId='KNOB_KEY', config={} if empty else dict(button=dict(keyCode=0, singleClick=dict(actions=[legacy], name='singleClick', type='MANUAL', enabled=False, show=False)))),
            dict(serialNo='0000000000000002', productId='KNOB_KEY', config={})]
        if empty:
            data[0]['module'][0]['config'] = []
        second = deepcopy(data[0]);second.update(id='p2',name='Second',default=False);data.append(second)
        snapshot = dict(device_id='wizard',target='192.168.1.20:5555',model='CB01',read_at='2026-11-15T12:00:00Z',backup='fixture.xml',profiles=data,hardware=dict(devices=[dict(serial=m['serialNo'],type=m['productId'],name=m['productId'],online=True) for m in data[0]['module']]))
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            root=Path(tmp);program=root/'Example Editor.exe';program.write_bytes(b'offline validation fixture')
            stack.enter_context(patch.object(server,'DATA_DIR',root))
            stack.enter_context(patch.dict(server.connection,target=snapshot['target'],snapshot=snapshot))
            adb=stack.enter_context(patch.object(server,'adb'))
            stack.enter_context(patch.object(server.companion,'start'))
            picker=stack.enter_context(patch.object(server,'program_picker',side_effect=[None,[str(program)]],create=True))
            http=make_server('127.0.0.1',0,server.app,threaded=True);host=f'127.0.0.1:{http.server_port}'
            stack.enter_context(patch.dict(server.app.config,ALLOWED_HOSTS={host}))
            threading.Thread(target=http.serve_forever,daemon=True).start()
            browser=pw.chromium.launch(channel='msedge');page=browser.new_page(viewport=dict(width=1600,height=1000))
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('**/api/preferences',lambda r:r.fulfill(json=dict(target='',setup_seen=True)))
            page.route('**/api/updates',lambda r:r.fulfill(json=dict(update_available=False,current_version='0.43.0',latest_version='0.43.0')))
            page.route('**/api/updates/status',lambda r:r.fulfill(json=dict(state='idle')))
            page.route('**/api/core/pair',lambda r:r.fulfill(json=dict(ok=True)))
            page.route('**/api/connect',lambda r:r.fulfill(json=snapshot))
            page.route('**/api/discover',lambda r:r.fulfill(json=dict(devices=[])))
            page.route('**/api/hardware',lambda r:r.fulfill(json=dict(target=snapshot['target'],hardware=snapshot['hardware'])))
            page.route('**/api/screen*',lambda r:r.fulfill(status=502,json=dict(error='Offline preview')))
            page.route('**/api/editor/icons/**',lambda r:r.fulfill(status=502,json=dict(error='Offline icon')))
            page.route('**/api/cube-previews',lambda r:r.fulfill(json=dict(previews={})))
            page.route('**/api/store/installed',lambda r:r.fulfill(json=dict(widgets=[])))
            page.route('**/api/editor/catalog',lambda r:r.fulfill(json=dict(apps=[] if empty else [dict(id='com.test.calculator',type='APPS',name='Calculator')])) )
            page.route('**/api/pc/connect',lambda r:r.fulfill(json={}))
            page.route('**/api/pc',lambda r:r.fulfill(json=dict(actions=server.companion.actions(),metrics={},status='Offline test')))
            try:
                page.goto('http://'+host)
                page.locator('#connection-open').click();page.locator('#manual-connection summary').click()
                page.locator('#target').fill(snapshot['target']);page.locator('#connect').click()
                expect(page.locator('#workspace')).to_be_visible()
                page.locator('#nav-editor').click();page.locator('#mode-actions').click()
                yield page,host,root,program,picker,legacy
                self.assertFalse(errors,errors);adb.assert_not_called()
            finally:
                browser.close();http.shutdown()

    def test_overview_selection_follows_the_device_across_status_updates(self):
        with sync_playwright() as pw, self.workspace(pw) as (page, *_):
            page.locator('#nav-overview').click()
            strip = page.locator('#hardware-preview')
            core = strip.locator('[data-layout-key="core"]')
            first = strip.locator('[data-layout-key="0000000000000001"]')
            second = strip.locator('[data-layout-key="0000000000000002"]')
            detail = page.locator('#hardware-detail')
            selected = strip.locator('[aria-pressed="true"]')
            expect(core).to_have_attribute('aria-pressed', 'true')
            first.click()
            expect(first).to_have_attribute('aria-pressed', 'true')
            expect(selected).to_have_count(1)
            expect(first).to_have_css('border-top-color', 'rgb(185, 178, 255)')
            expect(core).to_have_css('border-top-color', 'rgba(0, 0, 0, 0)')
            expect(detail).to_contain_text('0000000000000001')

            second.press('Enter')
            expect(second).to_have_attribute('aria-pressed', 'true')
            expect(first).to_have_attribute('aria-pressed', 'false')
            hardware = page.evaluate('structuredClone(snapshot.hardware)')
            target = page.evaluate('snapshot.target')
            next(d for d in hardware['devices'] if d['serial'] == '0000000000000002')['online'] = False
            page.route('**/api/hardware', lambda r: r.fulfill(json=dict(target=target, hardware=hardware)))
            page.evaluate('pollHardware()')
            expect(second).to_have_attribute('aria-pressed', 'true')
            expect(detail).to_contain_text('0000000000000002')
            expect(detail).to_contain_text('CoreBAR reports offline')

            expect(page.locator('#preview-refresh')).to_be_enabled()
            with page.expect_request('**/api/screen'):
                core.click()
            expect(core).to_have_attribute('aria-pressed', 'true')
            expect(selected).to_have_count(1)
            expect(detail).to_contain_text('Connected via ADB')

    def test_sidebar_profile_manager(self):
        from test_widget_images import png
        with sync_playwright() as pw, self.workspace(pw) as (page,host,*_):
            page.locator('#nav-profiles').click()
            page.locator('#profile-add').click()
            page.locator('#managed-name').fill('Gaming')
            page.locator('#managed-icon').set_input_files(dict(name='gaming.png',mimeType='image/png',buffer=png()))
            expect(page.locator('#managed-profiles img')).to_have_count(1)
            page.locator('#managed-default').check()
            page.locator('#managed-profiles button').first.click()
            page.once('dialog',lambda dialog:dialog.accept())
            page.locator('#profile-delete').click()
            page.locator('#profiles-save').click()
            expect(page.locator('#profiles-dialog')).not_to_be_visible()
            path='http://'+host+'/api/editor'
            headers={'X-Studio-Token':server.SESSION_TOKEN}
            saved=page.request.get(path,headers=headers).json()['draft']
            self.assertEqual([p['name'] for p in saved['profiles']], ['Second','Gaming'])
            self.assertTrue(saved['profiles'][1]['default'])
            self.assertTrue(saved['profiles'][1]['icon'].endswith('.png'))
            self.assertEqual(saved['base_profiles'][0]['name'],'Home')
            page.locator('#nav-profiles').click()
            page.locator('#managed-name').fill('Cancelled')
            page.locator('#profiles-cancel').click()
            self.assertEqual(page.request.get(path,headers=headers).json()['draft']['profiles'], saved['profiles'])

    def test_profile_menu_creates_and_saves_a_profile(self):
        with sync_playwright() as pw, self.workspace(pw) as (page, host, *_):
            select = page.get_by_label('Profile', exact=True)
            expect(select).to_be_enabled()
            expect(select).to_have_css('appearance', 'base-select')
            select.press('Space')
            expect(page.locator('#edit-profile:open')).to_have_count(1)
            page.get_by_role('option', name='+ New profile…').click()
            dialog = page.get_by_role('dialog', name='New profile')
            expect(dialog).to_be_visible()
            expect(dialog.get_by_label('Profile name')).to_be_focused()
            dialog.get_by_label('Profile name').fill('Work setup')
            dialog.get_by_role('button', name='Save profile').click()
            expect(dialog).not_to_be_visible()
            expect(select).to_have_value('2')
            expect(page.locator('#edit-profile-name')).to_have_value('Work setup')
            saved = page.request.get('http://'+host+'/api/editor',
                                     headers={'X-Studio-Token': server.SESSION_TOKEN}).json()['draft']
            self.assertEqual(len(saved['base_profiles']), 2)
            self.assertEqual([p['name'] for p in saved['profiles']], ['Home', 'Second', 'Work setup'])
            self.assertEqual(saved['profiles'][2]['homeData'], [])
            self.assertTrue(saved['profiles'][0]['default'])

    def test_drag_library_actions_into_one_gesture(self):
        with sync_playwright() as pw, self.workspace(pw) as (page, *_):
            page.locator('#action-devices [data-layout-key="0000000000000001"]').click()
            page.locator('#module-control-map [data-control="0"]').click()
            page.locator('[data-input-key="0:doubleClick"]').click()
            sequence = page.locator('#action-sequence')
            rows = sequence.locator('.sequence-item')
            library = page.locator('#action-ready')
            calculator = library.get_by_role('button', name='Launch Calculator', exact=True)
            volume = library.get_by_role('button', name='Volume up', exact=True)
            page.locator('[data-action-type="website"]').drag_to(sequence.locator('.action-drop-hint'))
            expect(rows).to_have_count(1)
            expect(rows.first).to_contain_text('Open website')
            expect(rows.first).to_contain_text('Setup in progress')
            expect(sequence).not_to_contain_text('Drop the first action here')
            page.locator('#action-setup-cancel').click()
            expect(rows).to_have_count(0)
            calculator.drag_to(sequence.locator('.action-drop-hint'))
            expect(rows).to_have_count(1)
            volume.drag_to(sequence.locator('.action-drop-hint'))
            expect(rows).to_have_count(2)
            rows.last.drag_to(rows.first, target_position=dict(x=10, y=3))
            expect(rows.first).to_contain_text('Volume up')
            page.locator('[data-action-type="website"]').drag_to(rows.first, target_position=dict(x=10,y=3))
            expect(rows).to_have_count(3)
            expect(rows.first).to_contain_text('Open website')
            expect(rows.nth(1).locator('.step-number')).to_have_text('02')
            def assert_desktop_columns():
                left, center, right = [page.locator(selector).bounding_box() for selector in
                                       ('#action-step-type', '#assigned-actions', '#action-step-settings')]
                self.assertLess(left['x'] + left['width'], center['x'])
                self.assertLess(center['x'] + center['width'], right['x'])
                self.assertAlmostEqual(center['y'], right['y'], delta=1)
            assert_desktop_columns()
            page.locator('#action-target').fill('https://example.com')
            page.locator('#action-name').fill('Documentation')
            page.locator('#action-setup-submit').click()
            expect(rows).to_have_count(3)
            expect(rows.first).to_contain_text('Documentation')
            rows.first.get_by_role('button', name='Edit', exact=True).click()
            assert_desktop_columns()
            page.locator('#action-setup-cancel').click()
            page.locator('[data-input-key="0:singleClick"]').click()
            expect(rows).to_have_count(1)
            page.locator('[data-input-key="0:doubleClick"]').click()
            expect(rows).to_have_count(3)
            page.set_viewport_size(dict(width=480,height=850))
            expect(calculator).to_be_visible()
            calculator.click()
            expect(rows).to_have_count(4)
            bounds = page.locator('#action-board').bounding_box()
            self.assertLessEqual(bounds['x'] + bounds['width'], 481)

    def test_website_program_core_app_edit_and_saved_action(self):
        with sync_playwright() as pw, self.workspace(pw) as (page,host,root,program,picker,legacy):
            first=page.locator('#action-devices [data-layout-key="0000000000000001"]')
            first.click()
            page.locator('#module-control-map [data-control="0"]').click()
            expect(page.locator('#action-step-type')).not_to_be_visible()
            expect(page.locator('#action-step-settings')).not_to_be_visible()
            page.locator('[data-input-key="0:singleClick"]').click()
            expect(page.locator('#action-step-type')).to_be_visible()
            expect(page.locator('#action-step-settings')).not_to_be_visible()
            expect(page.locator('#action-sequence .sequence-item')).to_have_count(1)
            page.locator('[data-action-type="website"]').click()
            expect(page.locator('#action-target')).to_have_attribute('type','url')
            expect(page.locator('#action-browse-program')).not_to_be_visible()
            page.locator('#action-target').fill('file:///invalid.exe')
            page.locator('#action-setup-submit').click()
            expect(page.locator('#action-setup-error')).to_contain_text('http://')
            expect(page.locator('#action-sequence .sequence-pending')).to_have_count(1)
            expect(page.locator('#action-sequence .sequence-item')).to_have_count(2)
            page.locator('#action-target').fill('https://example.com/docs')
            page.locator('#action-name').fill('Documentation')
            pending=[]
            page.route('**/api/pc/website-step',lambda r:pending.append(r))
            page.locator('#action-setup-submit').click()
            expect(page.locator('#draft-save')).to_be_disabled()
            page.locator('#action-devices [data-layout-key="0000000000000002"]').click()
            expect(first).to_have_attribute('aria-pressed','true')
            self.assertEqual(len(pending),1)
            response=page.request.fetch(pending[0].request)
            pending[0].fulfill(response=response)
            page.unroute('**/api/pc/website-step')
            expect(page.locator('#action-sequence .sequence-item')).to_have_count(2)
            expect(page.locator('#action-feedback')).to_contain_text('Action added')
            expect(page.locator('#action-step-settings')).not_to_be_visible()
            page.locator('#action-sequence .sequence-item').last.get_by_role('button',name='Edit',exact=True).click()
            expect(page.locator('#action-target')).to_have_value('https://example.com/docs')
            page.locator('#action-target').fill('https://example.com/new')
            page.locator('#action-setup-submit').click()
            expect(page.locator('#action-feedback')).to_contain_text('Action updated')
            expect(page.locator('#action-sequence .sequence-item')).to_have_count(2)
            page.locator('[data-input-key="0:doubleClick"]').click()
            expect(page.locator('#action-step-settings')).not_to_be_visible()
            page.locator('[data-action-type="program"]').click()
            expect(page.locator('#action-target')).to_have_attribute('type','text')
            page.locator('#action-browse-program').click()
            expect(page.locator('#action-target')).to_have_value('')
            page.locator('#action-browse-program').click()
            expect(page.locator('#action-target')).to_have_value(str(program))
            self.assertEqual(picker.call_count,2)
            page.locator('#action-name').fill('Editor')
            page.locator('#action-setup-submit').click()
            expect(page.locator('#action-sequence .sequence-item')).to_have_count(1)
            page.locator('#action-devices [data-layout-key="0000000000000002"]').click()
            page.locator('#module-control-map [data-control="0"]').click()
            page.locator('[data-input-key="0:singleClick"]').click()
            page.locator('[data-action-type="pc-action"]').click()
            page.locator('#action-choice').select_option(label='Editor')
            page.locator('#action-setup-submit').click()
            expect(page.locator('#action-sequence .sequence-item')).to_contain_text('Editor')
            first.click();page.locator('#module-control-map [data-control="0"]').click();page.locator('[data-input-key="0:longPress"]').click()
            page.locator('[data-action-type="core-app"]').click()
            page.locator('#action-choice').select_option(label='Launch Calculator')
            page.locator('#action-setup-submit').click()
            expect(page.locator('#action-sequence .sequence-item')).to_contain_text('Launch Calculator')
            page.locator('[data-input-key="0:singleClick"]').click()
            page.locator('#action-sequence .sequence-item').last.get_by_role('button',name='\u2191',exact=True).click()
            expect(page.locator('#action-sequence .sequence-item').first).to_contain_text('Documentation')
            page.locator('#action-sequence .sequence-item').last.get_by_role('button',name='Remove',exact=True).click()
            expect(page.locator('#action-sequence .sequence-item')).to_have_count(1)
            page.locator('#action-undo').click()
            expect(page.locator('#action-sequence .sequence-item')).to_have_count(2)
            page.locator('[data-action-type="website"]').click();page.locator('#action-target').fill('https://cancelled.example')
            page.locator('#action-setup-cancel').click()
            expect(page.locator('#action-step-settings')).not_to_be_visible()
            expect(page.locator('#action-sequence .sequence-item')).to_have_count(2)
            page.locator('#draft-save').click();expect(page.locator('#draft-status')).to_contain_text('Draft saved')
            saved=page.request.get('http://'+host+'/api/editor',headers={'X-Studio-Token':server.SESSION_TOKEN}).json()['draft']
            modules={m['serialNo']:m for m in saved['profiles'][0]['module']}
            knob=modules['0000000000000001']['config']['button']
            self.assertEqual(knob['singleClick']['actions'][1],legacy)
            pcid=knob['doubleClick']['actions'][0]['values'][0]['value']['payload']['params']['id']
            self.assertEqual(modules['0000000000000002']['config']['button']['singleClick']['actions'][0]['values'][0]['value']['payload']['params']['id'],pcid)
            self.assertEqual(knob['longPress']['actions'][0]['values'][0]['value'],'com.test.calculator')
            actions=json.loads((root/'pc-actions.json').read_text())
            self.assertFalse(any(a['kind']=='url' for a in actions))
            self.assertEqual(knob['singleClick']['actions'][0]['target'],'https://example.com/new')
            expect(page.locator('#action-ready')).not_to_contain_text('Documentation')
            self.assertFalse(any(a['target']=='https://cancelled.example' for a in actions))
            self.assertEqual(saved['profiles'][1]['module'][1]['config']['button']['singleClick']['actions'],[legacy])
            # A hardware poll must not erase an unfinished form.
            page.locator('[data-action-type="website"]').click();page.locator('#action-target').fill('https://example.com/preview')
            page.evaluate('renderHardware()')
            expect(page.locator('#action-target')).to_have_value('https://example.com/preview')
            for width in [1920,390]:
                page.set_viewport_size(dict(width=width,height=1000))
                page.locator('#action-step-settings').scroll_into_view_if_needed()
                page.screenshot(path=str(server.ROOT/f'data/qa/action-wizard-{width}.png'),full_page=True)
                self.assertTrue(page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
            page.locator('#edit-profile').select_option('1')
            expect(page.locator('#action-config')).not_to_be_visible()
            page.locator('#action-devices [data-layout-key="0000000000000001"]').click()
            page.locator('#module-control-map [data-control="0"]').click()
            expect(page.locator('#action-step-type')).not_to_be_visible()

    def test_old_website_stays_on_assigned_button_only(self):
        with sync_playwright() as pw, self.workspace(pw,empty=True) as (page,host,*_):
            headers={'X-Studio-Token':server.SESSION_TOKEN}
            for name in ('Old website','Removed website'):
                response=page.request.post('http://'+host+'/api/pc/actions',headers=headers,
                    data=dict(name=name,kind='url',target='https://example.org',device_id='wizard'))
                self.assertTrue(response.ok)
                if name=='Old website':
                    first=response.json()['action']['id']
            draft=page.request.get('http://'+host+'/api/editor',headers=headers).json()['draft']
            module=draft['profiles'][0]['module'][1]
            module['config']={'button':dict(keyCode=0,singleClick=dict(actions=[dict(type='PC_CONTROL',
                values=[dict(id='1',value=dict(output=10,payload=dict(action='studioAction',params=dict(id=first))))])]))}
            self.assertTrue(page.request.post('http://'+host+'/api/editor/draft',headers=headers,data=draft).ok)
            page.reload()
            page.locator('#connection-open').click();page.locator('#manual-connection summary').click()
            page.locator('#target').fill('192.168.1.20:5555');page.locator('#connect').click()
            page.locator('#nav-editor').click()
            page.locator('#mode-actions').click()
            page.locator('#action-devices .knob_key').first.click()
            page.locator('#module-control-map [data-control="0"]').click()
            page.locator('[data-input-key="0:singleClick"]').click()
            expect(page.locator('#action-sequence')).to_contain_text('Old website')
            expect(page.locator('#action-ready')).not_to_contain_text('Old website')
            expect(page.locator('#action-ready')).not_to_contain_text('Removed website')

    def test_sound_controls_keep_operation_and_destination_on_edit(self):
        with sync_playwright() as pw, self.workspace(pw,empty=True) as (page,*_):
            page.locator('#action-devices .knob_key').first.click()
            page.locator('#module-control-map [data-control="0"]').click()
            page.locator('[data-input-key="0:singleClick"]').click()
            for kind, operation in [('volume','down'),('mute','toggle'),('music','previous')]:
                page.locator(f'[data-action-type="{kind}"]').click()
                page.locator('#action-media-destination').select_option('core')
                if kind!='mute':
                    page.locator('#action-media-operation').select_option(operation)
                page.locator('#action-setup-submit').click()
                row=page.locator('#action-sequence .sequence-item').last
                expect(row).to_contain_text('Core')
                row.get_by_role('button',name='Edit').click()
                expect(page.locator('#action-media-destination')).to_have_value('core')
                expect(page.locator('#action-media-operation')).to_have_value(operation)
                page.locator('#action-setup-cancel').click()
            page.locator('#draft-save').click()
            expect(page.locator('#draft-status')).to_contain_text('Draft saved')

    def test_window_placement_links_to_the_opened_website(self):
        layout=dict(display='DISPLAY2',monitor='monitor-2',rect=[12,24,800,600],maximized=False)
        with sync_playwright() as pw, self.workspace(pw,empty=True) as (page,host,*_), patch('window_placement.launch',return_value='tracked') as launch, patch('window_placement.capture',return_value=layout) as capture:
            page.locator('#action-devices [data-layout-key="0000000000000001"]').click()
            page.locator('#module-control-map [data-control="0"]').click()
            page.locator('[data-input-key="0:singleClick"]').click()
            page.locator('[data-action-type="website"]').click()
            page.locator('#action-target').fill('https://github.com')
            page.locator('#action-setup-submit').click()
            page.locator('[data-action-type="place"]').click()
            expect(page.locator('#placement-source')).to_contain_text('https://github.com')
            expect(page.locator('#action-setup-submit')).to_be_disabled()
            page.locator('#placement-open').click()
            page.locator('#action-setup-submit').click()
            expect(page.locator('.placement-parent')).to_contain_text('Linked to Place window')
            expect(page.locator('.placement-child')).to_contain_text('DISPLAY2')
            self.assertEqual(launch.call_args.args[0]['target'],'https://github.com')
            capture.assert_called_once_with('tracked')
            page.locator('#draft-save').click()
            expect(page.locator('#draft-status')).to_contain_text('Draft saved')

    def test_delay_is_visible_on_drop_and_keeps_unit_in_saved_sequence(self):
        with sync_playwright() as pw, self.workspace(pw,empty=True) as (page,host,*_):
            page.locator('#action-devices [data-layout-key="0000000000000001"]').click()
            page.locator('#module-control-map [data-control="0"]').click()
            page.locator('[data-input-key="0:singleClick"]').click()
            sequence = page.locator('#action-sequence')
            page.locator('[data-action-type="delay"]').drag_to(sequence.locator('.action-drop-hint'))
            expect(sequence.locator('.sequence-pending')).to_contain_text('Delay')
            for idx,(amount,unit) in enumerate([('250','ms'),('1.5','s'),('2','min')]):
                if idx:
                    sequence.get_by_role('button',name='Edit',exact=True).click()
                page.locator('#action-delay-amount').fill(amount)
                page.locator('#action-delay-unit').select_option(unit)
                page.locator('#action-setup-submit').click()
                expect(sequence.locator('.sequence-item')).to_have_count(1)
                expect(sequence).to_contain_text(amount+' '+unit)
            page.locator('#draft-save').click()
            data=page.request.get('http://'+host+'/api/editor',headers={'X-Studio-Token':server.SESSION_TOKEN}).json()
            scene=data['draft']['profiles'][0]['module'][1]['config']['button']['singleClick']
            self.assertTrue(scene['_studioSequence'])
            self.assertEqual(scene['actions'],[dict(type='STUDIO_DELAY',amount=2,unit='min')])

    def test_empty_actions_and_cancel_do_not_change_draft(self):
        with sync_playwright() as pw, self.workspace(pw,empty=True) as (page,host,root,program,picker,legacy):
            before=page.request.get('http://'+host+'/api/editor',headers={'X-Studio-Token':server.SESSION_TOKEN}).json()['draft']['profiles']
            page.locator('#action-devices [data-layout-key="0000000000000001"]').click()
            page.locator('#module-control-map [data-control="0"]').click()
            page.locator('[data-input-key="0:singleClick"]').click()
            for kind in ['pc-action','core-app']:
                page.locator(f'[data-action-type="{kind}"]').click()
                expect(page.locator('#action-choice-empty')).to_be_visible()
                expect(page.locator('#action-setup-submit')).to_be_disabled()
            page.locator('#action-setup-cancel').click()
            after=page.request.get('http://'+host+'/api/editor',headers={'X-Studio-Token':server.SESSION_TOKEN}).json()['draft']['profiles']
            self.assertEqual(before,after)
            self.assertFalse((root/'pc-actions.json').exists())
