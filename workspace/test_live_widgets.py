import base64
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

import live_widgets as live
import studio_contract
import widget_scene


class LiveTests(unittest.TestCase):
    def setUp(self):
        self.spec = dict(kind='scene', packageId='example', widgetKey='weather', companionApp='org.example.app')
        node = dict(op='text', box=[0,0,1000,1000], text='{values.live.data.value}')
        layout = dict(small=dict(elements=[node]), large=dict(elements=[node]), expanded=[node])
        self.panel = dict(api=2, layout=layout, live=dict(api=1, interval=60, secretLabel='Key', expandedSlots=5))
        self.record = dict(type='corebar-app', id='example', bundledWidgets=True, artifact=dict(sha256='abc'),
                           android=dict(packageId='org.example.app', signerSha256='certificate'),
                           widgets=[dict(id='weather', kind='scene', studio=self.panel)])
        self.records = {'example:pc':self.record}

    def test_contract(self):
        studio_contract.validate(self.panel,'scene')
        for bad in [dict(interval=0),dict(api=True),dict(expandedSlots=6),dict(url='bad'),dict(secretLabel='')]:
            with self.assertRaises(ValueError):
                studio_contract.validate(dict(self.panel,live={**self.panel['live'],**bad}),'scene')
        self.assertFalse(live.binding(self.records,dict(self.spec,companionApp='org.unrelated')))
        studio_contract.apply_installed_settings({'card':self.spec},self.records)
        self.spec['_live']=dict(data=dict(value=12))
        frames=widget_scene.frames(self.spec,self.panel['layout'],{},{},'Weather',0)
        self.assertEqual(frames['expanded']['width'],1380)
        self.spec['_live']['data']['value']=13
        self.assertNotEqual(frames['large'],widget_scene.frames(self.spec,self.panel['layout'],{},{},'Weather',0)['large'])

    def test_exchange(self):
        private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        der=private.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
        state={}
        def adb(*args,**kwargs):
            if 'getprop' in args:return 'device'
            if 'pm' in args:return 'package:/data/app/org.example.app-1/base.apk'
            if 'sha256sum' in args:return 'abc base.apk'
            if 'dumpsys' in args:return 'userId=10098'
            if 'id' in args:return '10098'
            if 'exec-in' in args:
                self.assertNotIn(b'my-token',kwargs['input_data'])
                state.update(json.loads(kwargs['input_data']))
            if 'exec-out' in args:
                result=dict(api=1,revision=state['revision'])
                if state['operation']=='key':
                    result['publicKey']=base64.b64encode(der).decode()
                else:
                    self.assertEqual(private.decrypt(base64.b64decode(state['sealed']),
                        padding.OAEP(mgf=padding.MGF1(hashes.SHA1()),algorithm=hashes.SHA256(),label=None)),b'my-token')
                    result['pages']=[dict(value=42)]
                return json.dumps(result).encode()
        server=SimpleNamespace(adb=adb)
        self.assertEqual(live.exchange(server,'device','host',self.record,self.spec,b'my-token'),[dict(value=42)])
        self.record['artifact']['sha256']='changed'
        with self.assertRaises(ValueError):live.exchange(server,'device','host',self.record,self.spec,b'my-token')
        for invalid in [dict(x=float('inf')),dict(x='a'*161),{'bad-key':1},[1]*257]:
            with self.assertRaises(ValueError):live.validate_data(invalid)

    def test_scoped_secret(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(live,'protect',lambda b: b[::-1]):
            server=SimpleNamespace(DATA_DIR=Path(temp),connection=dict(snapshot=dict(device_id='one')),
                                   store=SimpleNamespace(records=lambda:self.records))
            bridge=live.LiveWidgets(server)
            body=dict(self.spec,device='one')
            self.assertTrue(bridge.configure(dict(body,secret='fake-token')))
            path=bridge.path('one',self.record,'weather')
            self.assertNotIn('fake-token',path.read_text())
            self.assertFalse(bridge.path('two',self.record,'weather').exists())
            self.assertFalse(bridge.configure(dict(body,remove=True)))
            self.assertFalse(path.exists())
