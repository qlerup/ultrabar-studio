import copy, hashlib, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import server,store

def fixture():
    payload=json.dumps({'pluginApi':1,'widgets':[{'name':'Test clock','kind':'clock'}]}).encode()
    p=dict(schemaVersion=1,id='studio.test',name='Test presets',description='Test plugin',version='1.0.0',type='studio-plugin',license='Test',source='https://github.com/qlerup/ultrabar-store',compatibility=dict(minStudioVersion='0.18.0',hostApi=1),permissions=[],artifact=dict(url=store.ASSET_PREFIX+'test/test.json',size=len(payload),sha256=hashlib.sha256(payload).hexdigest()))
    return p,payload

class StoreTests(unittest.TestCase):
    def test_catalog_and_update_use_static_downloads_even_when_counts_fail(self):
        import io,package_stats
        p,raw=fixture();old=copy.deepcopy(p);p['version']='1.0.1'
        self.service.save({p['id']+':pc':old})
        urls=[]
        def open_download(req,**kwargs):
            urls.append(req.full_url)
            if req.full_url.startswith(store.CATALOG_URL):return io.BytesIO(json.dumps(dict(schemaVersion=1,packages=[p])).encode())
            self.assertEqual(req.full_url,p['artifact']['url']);return io.BytesIO(raw)
        with patch.object(store,'build_opener') as opener,patch.object(package_stats,'published_counts',side_effect=OSError('counts offline')),patch.object(server,'adb') as adb:
            opener.return_value.open.side_effect=open_download
            self.service.stats.remember([p]);self.service.stats.refresh(list(self.service.stats.packages.values()))
            self.service.job=dict(state='running')
            self.service.install(dict(id=p['id'],version=p['version'],sha256=p['artifact']['sha256']))
            self.assertEqual(self.service.status()['state'],'complete');self.assertTrue(self.service.status()['is_update'])
            self.assertEqual(len(urls),2)
            self.assertTrue(urls[0].startswith(store.CATALOG_URL));self.assertEqual(urls[1],p['artifact']['url'])
            self.assertFalse(any('api.github.com' in u for u in urls));adb.assert_not_called()
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.data=patch.object(server,'DATA_DIR',Path(self.tmp.name));self.data.start();self.addCleanup(self.data.stop)
        self.service=store.Store(server)
    def install(self,p,payload,**overrides):
        def fetch(url,limit,destination=None):
            destination.write(payload);return len(payload)
        self.service.job={'state':'running'}
        body=dict(id=p['id'],version=p['version'],sha256=p['artifact']['sha256']);body.update(overrides)
        with patch.object(store,'catalog',return_value=[p]),patch.object(store,'fetch',side_effect=fetch):self.service.install(body)
        return self.service.status()
    def test_install_keeps_utf8_library_records_readable(self):
        package, payload = fixture()
        package['name'] = 'Skærm ” — Mørke'
        self.assertEqual(self.install(package, payload)['state'], 'complete')
        next_package = dict(package, id='studio.next')
        self.assertEqual(self.install(next_package, payload)['state'], 'complete')
        records = self.service.records()
        self.assertEqual(records['studio.test:pc']['name'], package['name'])
        self.assertEqual(records['studio.next:pc']['name'], next_package['name'])

    def test_install_and_remove_declarative_plugin(self):
        p,raw=fixture();self.assertEqual(self.install(p,raw)['state'],'complete')
        self.assertEqual(self.service.templates()[0]['name'],'Test clock')
        self.service.remove_plugin(p['id']);self.assertEqual(self.service.templates(),[])
    def test_integrity_failure_leaves_previous_installation(self):
        p,raw=fixture();self.install(p,raw);before=self.service.records()
        self.assertEqual(self.install(p,b'wrong bytes')['state'],'error')
        self.assertEqual(self.service.records(),before)
    def test_catalog_change_requires_review_again(self):
        p,raw=fixture();self.assertEqual(self.install(p,raw,version='9.0.0')['state'],'error');self.assertEqual(self.service.records(),{})
    def test_uploader_matches_source_owner_and_survives_install(self):
        p,raw=fixture()
        self.assertEqual(store.validate_entry(p)['publisher'],'qlerup')
        p['publisher']='someone-else'
        with self.assertRaisesRegex(store.StoreError,'uploader'):store.validate_entry(p)
        p['publisher']='qlerup';self.install(p,raw)
        self.assertEqual(next(iter(self.service.records().values()))['publisher'],'qlerup')
    def test_future_host_api_and_no_downgrade(self):
        p,raw=fixture();p['compatibility']['hostApi']=2;self.assertEqual(self.install(p,raw)['state'],'error')
        p['compatibility']['hostApi']=1;p['version']='2.0.0';self.install(p,raw)
        p['version']='1.0.0';self.assertEqual(self.install(p,raw)['state'],'error')
    def test_untrusted_artifacts_and_corrupt_catalog(self):
        p,_=fixture()
        for url in ['http://github.com/qlerup/ultrabar-store/releases/download/a/a.apk','https://evil.example/a.apk',store.ASSET_PREFIX+'../a.apk',store.ASSET_PREFIX+'a/a.apk?x=1']:
            q=copy.deepcopy(p);q['artifact']['url']=url
            with self.assertRaises(store.StoreError):store.validate_entry(q)
        with patch.object(store,'fetch',return_value=b'{"schemaVersion":2,"packages":[]}'):
            with self.assertRaises(store.StoreError):store.catalog()
    def test_presets_cannot_execute_code(self):
        for widget in [{'name':'x','kind':'clock','script':'evil()'},{'name':'x','kind':'shell'},{'name':'x','kind':'clock','background':'url(evil)'}]:
            with self.assertRaises(store.StoreError):store.plugin_templates(json.dumps(dict(pluginApi=1,widgets=[widget])).encode())
    def test_protected_endpoints(self):
        client=server.app.test_client()
        for method,path in [('get','/api/store'),('post','/api/store/install')]:
            self.assertEqual(getattr(client,method)(path,headers={'Host':'127.0.0.1:8741'}).status_code,403)
    def test_core_identity_is_checked_before_adb_install(self):
        from types import SimpleNamespace
        p,raw=fixture();p.update(type='corebar-app',android=dict(packageId='dk.test.clock',versionCode=1,minSdk=26,signerSha256='a'*64))
        p['compatibility'].update(models=['CB01'],abis=['armeabi-v7a'])
        def adb(*args,**kw):
            if args[-1]=='ro.serialno':return 'actual-core'
            if args[-1]=='ro.product.cpu.abi':return 'armeabi-v7a'
            if args[-1]=='ro.build.version.sdk':return '29'
            return 'Packages:\n versionCode=1'
        with patch.dict(server.connection,target='10.0.0.2:5555',snapshot=dict(device_id='expected-core',model='CB01')),patch.object(server,'adb',side_effect=adb),patch.object(store,'inspect_apk'),patch.object(store.subprocess,'run') as install:
            self.assertEqual(self.install(p,raw,device_id='expected-core')['state'],'complete')
            with self.assertRaisesRegex(store.StoreError,'identity'):
                self.service.deploy_dependencies([dict(homeData=[dict(type='APPS',id=p['android']['packageId'])])],'expected-core',lambda _:None)
            install.assert_not_called()
        with patch.dict(server.connection,target='10.0.0.2:5555',snapshot=dict(device_id='actual-core',model='CB01')),patch.object(server,'adb',side_effect=adb),patch.object(store,'inspect_apk'),patch.object(store.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=b'Success')) as install:
            self.assertEqual(self.install(p,raw,device_id='actual-core')['state'],'complete')
            install.assert_not_called()
            self.service.deploy_dependencies([dict(homeData=[dict(type='APPS',id=p['android']['packageId'])])],'actual-core',lambda _:None)
            self.assertIn('dk.test.clock',[x['android']['packageId'] for x in self.service.records().values()])
            args=install.call_args.args[0];self.assertIn('-r',args);self.assertNotIn('-d',args)
            install.reset_mock()
            with patch.object(store, 'installed_digest', return_value=p['artifact']['sha256']):
                self.service.deploy_dependencies([dict(homeData=[dict(type='APPS',id=p['android']['packageId'])])],
                                                 'actual-core', lambda _: None)
            install.assert_not_called()

    def test_apk_signature_parser_rejects_invalid_input(self):
        p=Path(self.tmp.name)/'bad.apk';p.write_bytes(b'not an APK')
        with self.assertRaises(store.StoreError):store.v2_signers(p)


class WidgetPackageTests(StoreTests):
    def test_widget_install_is_local_until_deploy(self):
        p,_=fixture();p['type']='corebar-widget'
        raw=json.dumps(dict(widgetApi=1,runtime='studio-native-v1',widgets=[dict(id='clock',name='Clock and date',kind='clock',hourFormat='24',showSeconds=True,showDate=True)])).encode()
        p['artifact'].update(size=len(raw),sha256=hashlib.sha256(raw).hexdigest())
        with patch.object(server,'adb') as adb,patch.object(server.native_widgets,'prepare') as prepare:
            self.assertEqual(self.install(p,raw)['state'],'complete')
            adb.assert_not_called();prepare.assert_not_called()
        template=self.service.templates()[0]
        self.assertTrue(template['_widgetPackage']);self.assertEqual(template['_storeVersion'],'1.0.0')
        from native_widgets import specifications
        spec={k:template[k] for k in ('kind','hourFormat','showSeconds','showDate')};spec['accent']='#abcdef'
        widget=dict(id='studio_native_'+'a'*32,type='PC_CONTROL',param=dict(payload=dict(action='studioNative',params=spec)))
        self.assertEqual(specifications([dict(homeData=[widget])])[widget['id']]['hourFormat'],'24')
        spec['showSeconds']='false'
        from editor import EditError
        with self.assertRaises(EditError):specifications([dict(homeData=[widget])])
        self.service.remove_plugin(p['id']);self.assertEqual(self.service.templates(),[])
    def test_widget_package_rejects_scripts_and_unknown_settings(self):
        base=dict(id='clock',name='Clock',kind='clock')
        for changes in [dict(script='run'),dict(hourFormat='32'),dict(showDate='yes'),dict(kind='shell')]:
            w=dict(base,**changes)
            with self.assertRaises(store.StoreError):store.widget_package(json.dumps(dict(widgetApi=1,runtime='studio-native-v1',widgets=[w])).encode())


def icon_fixture():
    import io
    from PIL import Image
    output=io.BytesIO();Image.new('RGB',(256,256),'#b8adff').save(output,format='PNG');raw=output.getvalue()
    return dict(url=store.ASSET_PREFIX+'icons/test.png',size=len(raw),sha256=hashlib.sha256(raw).hexdigest()),raw

class IconTests(unittest.TestCase):
    def test_valid_png_and_rejected_corruption(self):
        icon,raw=icon_fixture();store.validate_icon_metadata(icon)
        self.assertEqual(store.validate_icon_bytes(raw,icon),raw)
        with self.assertRaises(store.StoreError):store.validate_icon_bytes(raw+b'x',icon)
    def test_reject_untrusted_url_and_oversize(self):
        icon,_=icon_fixture()
        for field,value in [('url','https://evil.example/icon.png'),('url',store.ASSET_PREFIX+'icons/../icon.png'),('size',262145)]:
            bad=dict(icon);bad[field]=value
            with self.assertRaises(store.StoreError):store.validate_icon_metadata(bad)
    def test_reject_wrong_dimensions(self):
        import io
        from PIL import Image
        output=io.BytesIO();Image.new('RGB',(128,256)).save(output,format='PNG');raw=output.getvalue()
        icon,_=icon_fixture();icon.update(size=len(raw),sha256=hashlib.sha256(raw).hexdigest())
        with self.assertRaises(store.StoreError):store.validate_icon_bytes(raw,icon)
    def test_cache_is_verified_and_unknown_icon_rejected(self):
        icon,raw=icon_fixture()
        with tempfile.TemporaryDirectory() as tmp,patch.object(server,'DATA_DIR',Path(tmp)):
            service=store.Store(server);service.remember_icons([dict(icon=icon)])
            with patch.object(store,'fetch',return_value=raw) as download:
                self.assertEqual(service.icon(icon['sha256']),raw);self.assertEqual(service.icon(icon['sha256']),raw);download.assert_called_once()
            with self.assertRaises(store.StoreError):service.icon('a'*64)


class MeasurementOptionsTests(unittest.TestCase):
    def test_supported_choices_and_invalid_defaults(self):
        import copy
        w=dict(id='system-monitor',name='System Monitor',kind='cpu',kindOptions=['cpu','memory','gpu'])
        def parse(widget):return store.widget_package(json.dumps(dict(widgetApi=1,runtime='studio-native-v1',widgets=[widget])).encode())
        self.assertEqual(parse(w)[0]['kindOptions'],['cpu','memory','gpu'])
        for options in ([],['cpu'],['cpu','cpu'],['cpu','disk'],['memory','gpu'],'cpu'):
            bad=copy.deepcopy(w);bad['kindOptions']=options
            with self.assertRaises(store.StoreError):parse(bad)


class RepositoryLinksTests(unittest.TestCase):
    def test_pinned_source_resolves_to_package_repository(self):
        links=store.package_links(dict(source='https://github.com/alice/my-widget/blob/'+'a'*40+'/widget.json'))
        self.assertEqual(links,dict(repository='https://github.com/alice/my-widget',issues='https://github.com/alice/my-widget/issues',pulls='https://github.com/alice/my-widget/pulls'))
    def test_external_credentials_and_local_packages_have_no_links(self):
        for source in ('http://github.com/alice/widget','https://github.com.evil.example/alice/widget','https://github.com@evil.example/alice/widget','https://github.com/alice/widget?token=private','file:///tmp/widget','javascript:alert(1)'):
            self.assertEqual(store.package_links(dict(source=source)),{})
        self.assertEqual(store.package_links(dict(source='https://github.com/alice/widget',origin='local')),{})
    def test_open_uses_cached_package_link_and_ignores_arbitrary_client_url(self):
        server.store.remember_icons([dict(id='test.links',source='https://github.com/alice/my-widget/blob/'+'a'*40+'/widget.json')])
        client=server.app.test_client();headers={'Host':'127.0.0.1:8741','X-Studio-Token':server.SESSION_TOKEN}
        with patch.object(store.webbrowser,'open',return_value=True) as browser:
            result=client.post('/api/store/open-link',json=dict(id='test.links',kind='issues',url='https://evil.example'),headers=headers)
            self.assertEqual(result.status_code,200);browser.assert_called_once_with('https://github.com/alice/my-widget/issues')
            self.assertEqual(client.post('/api/store/open-link',json=dict(id='missing.package',kind='issues'),headers=headers).status_code,400)
            self.assertEqual(client.post('/api/store/open-link',json=dict(id='test.links',kind='delete'),headers=headers).status_code,400)
        self.assertEqual(client.post('/api/store/open-link',json={},headers={'Host':'127.0.0.1:8741'}).status_code,403)
