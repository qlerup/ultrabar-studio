import copy,io,json,tarfile,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from PIL import Image
import vivo,previews,widget_images
from editor import EditError

SERIAL='0000000000ABCDEF'
def profiles():return [dict(module=[dict(serialNo=SERIAL,productId='VIVO_CUBE',config=[dict(keyCode=101,widgetType=1,singleClick=dict(actions=[dict(type='PC_CONTROL')]))])])]

class VivoTests(unittest.TestCase):
    def test_default_upgrade_and_pressed_state_follow_assignments(self):
        with tempfile.TemporaryDirectory() as tmp:
            data=profiles()
            config=dict(canGateway=dict(endpoints=[dict(serialNumber=SERIAL,productId='VIVO_CUBE',extraConfig=dict(dataConfig=vivo.configuration(101)))]))
            saved=json.dumps(dict(configuration=config)).encode()
            def adb(*args,**kwargs):
                return saved if args[-1]=='/prefs' else '0'
            server=SimpleNamespace(DATA_DIR=Path(tmp),PREFERENCES='/prefs',adb=adb,parse_profiles=json.loads)
            legacy=widget_images.store_picture(server,(vivo.STATIC/'vivo-legacy.png').read_bytes())
            screens={SERIAL:dict(image=legacy['sha256'],clear=False,source='default',button=101)}
            previous=copy.deepcopy(screens)
            for assigned in (True,False):
                if not assigned:data[0]['module'][0]['config']=[]
                with patch.object(vivo,'upload') as upload,patch.object(vivo.screen_sync,'pause_for_artwork'):
                    vivo.deploy(server,data,screens,'target',previous_screens=previous,check_cache=False)
                raw=widget_images.normalize((vivo.STATIC/'vivo-default.png').read_bytes())
                pressed=None if assigned else (vivo.STATIC/'vivo-no-actions.png').read_bytes()
                self.assertNotEqual(screens[SERIAL]['image'],legacy['sha256'])
                self.assertEqual(upload.call_args.args[3],vivo.build_package(raw,101,pressed))
                previous=copy.deepcopy(screens)

    def test_compiled_picture_matches_cube_rgb565_archive(self):
        png=io.BytesIO();Image.new('RGBA',(256,128),'red').save(png,format='PNG')
        raw=vivo.build_package(png.getvalue());image=Image.open(io.BytesIO(previews.package_image(raw)))
        self.assertEqual(image.size,(192,192));self.assertEqual(image.getpixel((96,96)),(255,0,0,255));self.assertEqual(image.getpixel((0,0)),(0,0,0,255))
        self.assertEqual(image.getpixel((0,48)),(0,0,0,255))  # Fitted picture corner, not just screen corner.
        self.assertEqual(image.getpixel((96,48)),(255,0,0,255))
        square=io.BytesIO();Image.new('RGBA',(192,192),'white').save(square,format='PNG')
        package=vivo.build_package(square.getvalue());normal=Image.open(io.BytesIO(previews.package_image(package)))
        self.assertEqual(normal.getpixel((0,0)),(0,0,0,255));self.assertEqual(normal.getpixel((96,96)),(255,255,255,255))
        with tarfile.open(fileobj=io.BytesIO(package),mode='r:gz') as archive:
            pressed=Image.open(io.BytesIO(previews.decode_image(archive.extractfile('com_res101/pressed.bin').read())))
        self.assertEqual(pressed.getpixel((0,0)),(0,0,0,255));self.assertLess(pressed.getpixel((96,96))[0],255)
        preview=Image.open(io.BytesIO(vivo.picture_png(square.getvalue())))
        self.assertEqual(preview.getpixel((0,0)),(0,0,0));self.assertEqual(preview.getpixel((96,96)),(255,255,255))
        black=Image.open(io.BytesIO(previews.package_image(vivo.build_package(None))))
        self.assertEqual(black.convert('RGB').getextrema(),((0,0),(0,0),(0,0)))
    def test_clear_screen_requires_clearing_actions_and_rejects_other_buttons(self):
        value=dict(image=None,clear=True,button=101,source='blank');data=profiles()
        with self.assertRaises(EditError):vivo.validate({SERIAL:value},data)
        data[0]['module'][0]['config'][0]['singleClick']['actions']=[];vivo.validate({SERIAL:value},data)
        value.update(clear=False,image='a'*64,source='custom');data[0]['module'][0]['config'].append(dict(keyCode=102,singleClick=dict(actions=[{}])))
        with self.assertRaises(EditError):vivo.validate({SERIAL:value},data)
    def test_missing_registration_is_repaired_without_changing_other_endpoints_or_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            original=dict(canGateway=dict(endpoints=[dict(serialNumber=SERIAL,productId='VIVO_CUBE',extraConfig=dict(netConfig=dict(ssid='fixture',password='fixture'))),dict(serialNumber='unrelated',productId='KNOB_KEY',extraConfig=dict(keep=True))]),meshGateway=dict(endpoints=[]))
            state=copy.deepcopy(original)
            events=[]
            def adb(*args,**kwargs):
                if 'dumpsys' in args:return 'ServiceRecord{test u0 '+vivo.screen_sync.PACKAGE_ID+'/.SyncService}'
                if 'force-stop' in args:events.append('pause');return ''
                if 'start-foreground-service' in args:events.append('resume');return 'Starting service'
                if 'exec-out' in args:return json.dumps(dict(configuration=state)).encode()
                return '0'
            def request(target,adb,root,action,data):
                events.append('register');self.assertEqual(action,30300);state.clear();state.update(data)
            server=SimpleNamespace(DATA_DIR=Path(tmp),ROOT=Path(tmp),PREFERENCES='/prefs',adb=Mock(side_effect=adb),parse_profiles=lambda raw:json.loads(raw))
            stream=Mock();stream.query.return_value=[dict(serialNo=SERIAL,online=True)];context=Mock();context.__enter__=Mock(return_value=stream);context.__exit__=Mock(return_value=None)
            screens={}
            with patch.object(vivo.bridge,'request',side_effect=request),patch.object(vivo.bridge,'Stream',return_value=context),patch.object(vivo,'upload',side_effect=lambda *args:events.append('upload')) as upload,patch.object(vivo.time,'sleep'):
                vivo.deploy(server,profiles(),screens,'target')
            self.assertEqual(state['canGateway']['endpoints'][1],original['canGateway']['endpoints'][1])
            self.assertEqual(state['canGateway']['endpoints'][0]['extraConfig']['netConfig'],original['canGateway']['endpoints'][0]['extraConfig']['netConfig'])
            self.assertEqual(state['canGateway']['endpoints'][0]['extraConfig']['dataConfig'],vivo.configuration(101))
            self.assertEqual(screens[SERIAL]['button'],101);upload.assert_called_once()
            self.assertEqual(events,['pause','register','upload','resume'])
    def test_upload_requires_firmware_ack_and_matching_saved_bytes(self):
        raw=vivo.build_package(None)
        def adb(*args,**kwargs):
            if 'forward' in args:return '50000'
            if 'exec-out' in args:return raw
            return str(len(raw))
        server=SimpleNamespace(adb=Mock(side_effect=adb));opener=Mock();opener.open.return_value=io.BytesIO(b'{"state":200}')
        with patch.object(vivo,'build_opener',return_value=opener):vivo.upload(server,'target',SERIAL,raw)
        self.assertIn('serialNo='+SERIAL,opener.open.call_args.args[0].full_url)
        self.assertEqual(server.adb.call_args.args,('-s','target','forward','--remove','tcp:50000'))
        opener.open.return_value=io.BytesIO(b'{"state":-1,"msg":"file write fail"}')
        with patch.object(vivo,'build_opener',return_value=opener),self.assertRaisesRegex(EditError,"file write fail"):vivo.upload(server,'target',SERIAL,raw)

    def test_platform_header_is_ignored_only_when_comparing_existing_artwork(self):
        raw = vivo.build_package(None)
        self.assertEqual(raw[9], 255)
        for platform in (3, 10, 255):
            cached = raw[:9] + bytes([platform]) + raw[10:]
            def adb(*args, **kwargs):
                if 'forward' in args:return '50000'
                return cached if kwargs.get('binary') else str(len(cached))
            server = SimpleNamespace(adb=adb)
            self.assertFalse(vivo.has_saved_picture(server, 'target', SERIAL, [raw]))
            if cached != raw:
                opener = Mock()
                opener.open.return_value = io.BytesIO(b'{"state":200}')
                with patch.object(vivo, 'build_opener', return_value=opener), self.assertRaisesRegex(EditError, 'verified'):
                    vivo.upload(server, 'target', SERIAL, raw)

    def test_confirmed_firmware_timeouts_retry_the_same_archive_with_backoff(self):
        raw = vivo.build_package(None)
        def adb(*args, **kwargs):
            if 'forward' in args:return '50000'
            return raw if kwargs.get('binary') else str(len(raw))
        server = SimpleNamespace(adb=Mock(side_effect=adb))
        response = b'{"state":-1,"message":"timeout"}'
        for final in (b'{"state":200}', response):
            with self.subTest(final=final):
                opener, stage = Mock(), Mock()
                firmware = b'{"state":-1,"msg":"write timeout","data":null}'
                opener.open.side_effect = [io.BytesIO(r) for r in (firmware, response, firmware, final)]
                with patch.object(vivo, 'build_opener', return_value=opener), patch.object(vivo.time, 'sleep') as wait:
                    if final == response:
                        with self.assertRaisesRegex(EditError, 'after 4 attempts'):
                            vivo.upload(server, 'target', SERIAL, raw, stage)
                    else:
                        vivo.upload(server, 'target', SERIAL, raw, stage)
                self.assertEqual(opener.open.call_count, 4)
                self.assertIs(opener.open.call_args_list[0].args[0], opener.open.call_args_list[1].args[0])
                self.assertEqual(stage.call_count, 3)
                self.assertEqual([c.args[0] for c in wait.call_args_list], [1, 2, 4])
    def test_deploy_serializes_artwork_with_sync_and_restores_after_failure(self):
        for fail in (False,True):
            with self.subTest(failed_upload=fail),tempfile.TemporaryDirectory() as tmp:
                running=True;events=[]
                config=dict(canGateway=dict(endpoints=[dict(serialNumber=SERIAL,productId='VIVO_CUBE',extraConfig=dict(dataConfig=vivo.configuration(101)))]))
                def adb(*args,**kwargs):
                    nonlocal running
                    if 'dumpsys' in args:return 'ServiceRecord{fixture u0 '+vivo.screen_sync.PACKAGE_ID+'/.SyncService}'
                    if 'force-stop' in args:running=False;events.append('pause');return ''
                    if 'start-foreground-service' in args:
                        self.assertNotIn('-a',args)  # Preserve the user's saved mode.
                        running=True;events.append('resume');return 'Starting service'
                    if 'exec-out' in args:return json.dumps(dict(configuration=config)).encode()
                    return '0'
                def upload(*args):
                    self.assertFalse(running,'Background property commands must not overlap artwork')
                    events.append('upload')
                    if fail:raise EditError('firmware timeout')
                server=SimpleNamespace(DATA_DIR=Path(tmp),PREFERENCES='/prefs',adb=adb,parse_profiles=lambda raw:json.loads(raw))
                data=profiles();data[0]['module'][0]['config'][0]['singleClick']['actions']=[]
                screens={SERIAL:dict(image=None,clear=True,button=101,source='blank')}
                with patch.object(vivo,'upload',side_effect=upload):
                    if fail:
                        with self.assertRaisesRegex(EditError,'firmware timeout'):vivo.deploy(server,data,screens,'target')
                    else:vivo.deploy(server,data,screens,'target')
                self.assertTrue(running);self.assertEqual(events,['pause','upload','resume'])
    def test_latest_artwork_cache_case_is_used(self):
        raw=vivo.build_package(None);paths=[]
        def adb(*args,**kwargs):
            if args[2]=='shell':
                self.assertIn("stat -c '%s %Y'",args[-1])
                return str(len(raw))+(' 20' if SERIAL.lower()+'.tgz' in args[-1] else ' 10')
            paths.append(args[-1]);return raw
        result=previews.cube_previews([dict(serial=SERIAL,type='VIVO_CUBE')],'target',adb)
        self.assertIn('image',result[SERIAL]);self.assertTrue(paths[0].endswith(SERIAL.lower()+'.tgz'))

    def test_only_previously_confirmed_unchanged_artwork_is_skipped(self):
        for mode in ('unchanged','windows-header','unix-header','other-header','different-cache','actions-only',
                     'different-picture','unconfirmed','staged','previous-press','different-ack','damaged-payload'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp:
                raw=(Path(vivo.__file__).parent/'static/vivo-default.png').read_bytes()
                digest=widget_images.store_picture(SimpleNamespace(DATA_DIR=Path(tmp)),raw)['sha256']
                value=dict(image=digest,clear=False,button=101,source='default')
                screens={SERIAL:value};previous=copy.deepcopy(screens)
                if mode=='different-picture':previous[SERIAL]['source']='custom'
                if mode=='unconfirmed':previous={}
                config=dict(canGateway=dict(endpoints=[dict(serialNumber=SERIAL,productId='VIVO_CUBE',extraConfig=dict(dataConfig=vivo.configuration(101)))]))
                saved=json.dumps(dict(configuration=config)).encode();package=vivo.build_package(widget_images.read_picture(SimpleNamespace(DATA_DIR=Path(tmp)),digest),pressed=(vivo.STATIC/'vivo-no-actions.png').read_bytes())
                cached=package if mode not in ('different-cache','actions-only') else bytes([package[0]^1])+package[1:]
                if mode=='damaged-payload':cached=package[:-1]+bytes([package[-1]^1])
                if mode.endswith('-header'):
                    platform={'windows-header':10, 'unix-header':3, 'other-header':255}[mode]
                    cached=package[:9]+bytes([platform])+package[10:]
                def adb(*args,**kwargs):
                    if 'exec-out' in args:return saved if args[-1]=='/prefs' else cached
                    if 'stat -c' in args[-1]:return str(len(cached))
                    return ''
                server=SimpleNamespace(DATA_DIR=Path(tmp),PREFERENCES='/prefs',adb=Mock(side_effect=adb),parse_profiles=lambda raw:json.loads(raw))
                data=profiles();data[0]['module'][0]['config'][0]['singleClick']['actions']=[]
                with patch.object(vivo,'upload') as upload,patch.object(vivo.screen_sync,'pause_for_artwork') as pause:
                    uploads={SERIAL:None} if mode=='staged' else {SERIAL:'a'*64} if mode=='different-ack' else {}
                    vivo.deploy(server,data,screens,'target',previous_screens=previous,check_cache=mode!='actions-only',
                                uploads=uploads,previous_profiles=profiles() if mode=='previous-press' else data)
                    if mode=='unchanged' or mode.endswith('-header'):upload.assert_not_called();pause.assert_not_called()
                    else:upload.assert_called_once();pause.assert_called_once()

    def test_registered_cube_without_profile_and_previously_cleared_cube_get_default(self):
        for registered_only in (True,False):
            with self.subTest(registered_only=registered_only),tempfile.TemporaryDirectory() as tmp:
                data=[dict(module=[])] if registered_only else profiles()
                screens={} if registered_only else {SERIAL:dict(image=None,clear=True,source='blank',button=101)}
                if not registered_only:data[0]['module'][0]['config']=[]
                config=dict(canGateway=dict(endpoints=[dict(serialNumber=SERIAL,productId='VIVO_CUBE',extraConfig=dict(dataConfig=vivo.configuration(101)))]))
                saved=json.dumps(dict(configuration=config)).encode()
                archive=b''
                def adb(*args,**kwargs):
                    if args[-1]=='/prefs':return saved
                    if 'exec-out' in args:return archive
                    return str(len(archive))
                server=SimpleNamespace(DATA_DIR=Path(tmp),PREFERENCES='/prefs',adb=adb,parse_profiles=json.loads)
                with patch.object(vivo,'upload') as upload,patch.object(vivo.screen_sync,'pause_for_artwork'):
                    vivo.deploy(server,data,screens,'target',registered=[SERIAL],previous_screens=copy.deepcopy(screens),check_cache=False)
                    archive=upload.call_args.args[3]
                    img=Image.open(io.BytesIO(previews.package_image(archive))).convert('RGB')
                    self.assertEqual(img.size,(192,192))
                    self.assertEqual(img.getpixel((0,0)),(0,0,0))
                    self.assertIn((255,255,255),set(img.get_flattened_data()))
                    if registered_only:self.assertFalse(screens)
                    else:self.assertEqual(screens[SERIAL]['source'],'default')
                    vivo.deploy(server,data,screens,'target',registered=[SERIAL],previous_screens=copy.deepcopy(screens),check_cache=False)
                    upload.assert_called_once()
                    if registered_only:
                        # No profile stores this Cube's screen. Its cached default
                        # can still be an unconfirmed file from the last attempt.
                        uploads={SERIAL:None}
                        vivo.deploy(server,data,screens,'target',registered=[SERIAL],uploads=uploads)
                        self.assertEqual(upload.call_count,2)
                        vivo.deploy(server,data,screens,'target',registered=[SERIAL],uploads=uploads)
                        self.assertEqual(upload.call_count,2)
                        self.assertFalse(screens)
