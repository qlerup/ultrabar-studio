import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zipfile

import desktop_activity
from editor import atomic_json, draft_path
import program_contract
from store import Store


class ActivityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.server = SimpleNamespace(DATA_DIR=Path(folder.name),
                                     connection=dict(snapshot=dict(device_id='device'),target='target'),
                                     connected_serial=Mock(return_value='device'),
                                     adb=Mock(return_value='Broadcast completed: result=18'))
        self.package = 'org.example.viewer'
        self.record = dict(id='test.viewer',type='corebar-app',version='1.0.0',
                           compatibility=dict(minStudioVersion='0.52.95'),
                           android=dict(packageId=self.package), artifact=dict(sha256='a'*64),
                           settings=dict(api=1,fields=[dict(key='show',type='boolean',default=False,label='Show')]),
                           desktop=dict(api=1,help='Show status.',activity=dict(
                               intervalSeconds=5,bindings=dict(show='Viewer.exe'))))
        self.server.store = SimpleNamespace(records=lambda:{'test.viewer:pc':self.record},
                                            fingerprint=Store.fingerprint)
        fp = Store.fingerprint(self.record)
        self.receipt = dict(apps={self.package:[fp,None]},packages={'test.viewer':fp},settings={self.package:dict(show=True)})
        self.path = draft_path(self.server,'device').with_suffix('.deployed.json')
        self.monitor = desktop_activity.ActivityMonitor(self.server)

    @patch('desktop_activity.matching_names')
    def test_requires_deployed_enabled_rule_from_identical_package(self,names):
        self.monitor.poll(0)
        for receipt in (dict(self.receipt,in_progress=True),dict(self.receipt,packages={}),
                        dict(self.receipt,apps={}),dict(self.receipt,settings={self.package:dict(show=False)}),
                        dict(self.receipt,settings={self.package:dict(show='yes')})):
            atomic_json(self.path,receipt)
            self.monitor.poll(1)
        self.record['version']='1.0.1'
        atomic_json(self.path,self.receipt)
        self.monitor.poll(2)
        names.assert_not_called()
        self.server.adb.assert_not_called()

    @patch('desktop_activity.installed_digest',return_value='a'*64)
    @patch('desktop_activity.matching_names',return_value={'viewer.exe'})
    def test_notify_only_setting_and_boolean_on_matching_core(self,names,digest):
        atomic_json(self.path,self.receipt)
        self.monitor.poll(0)
        self.monitor.poll(4)
        names.assert_called_once_with({'viewer.exe'})
        self.server.adb.assert_called_once_with('-s','target','shell','am','broadcast','--include-stopped-packages',
            '-n',self.package+'/.StudioActivityReceiver','-a',self.package+'.STUDIO_ACTIVITY',
            '--es','setting','show','--ez','active','true',timeout=5)
        names.return_value=set()
        self.monitor.poll(5)
        self.assertEqual(self.server.adb.call_args.args[-1],'false')
        self.monitor.poll(10)
        self.assertEqual(self.server.adb.call_count,2)
        names.return_value={'viewer.exe'}
        self.server.connected_serial.return_value='different'
        self.monitor.poll(15)
        self.server.connected_serial.return_value='device'
        digest.return_value='b'*64
        self.monitor.poll(20)
        self.assertEqual(self.server.adb.call_count,2)

    @patch('desktop_activity.matching_names', return_value=set())
    def test_rules_cached_until_library_receipt_or_device_changes(self, names):
        atomic_json(self.path, self.receipt)
        with patch('desktop_activity.enabled_rules', wraps=desktop_activity.enabled_rules) as read:
            self.monitor.poll(0)
            self.monitor.poll(1)
            self.monitor.poll(5)
            self.assertEqual(read.call_count, 1)
            self.assertEqual(names.call_count, 2)
            self.record['version'] = '2.0.0'
            atomic_json(self.server.DATA_DIR / 'store' / 'installed.json', self.record)
            self.monitor.poll(10)
            self.assertEqual(read.call_count, 2)
            self.assertEqual(names.call_count, 2)
            self.record['version'] = '1.0.0'
            atomic_json(self.path, self.receipt)
            self.monitor.poll(11)
            self.assertEqual(names.call_count, 3)
            self.server.connection['snapshot']['device_id'] = 'another'
            self.monitor.poll(18)
            self.assertEqual(names.call_count, 3)
            self.assertFalse(self.monitor.rules)

    def test_manifest_and_signed_instructions_must_match(self):
        apk = self.path.with_suffix('.apk')
        apk.parent.mkdir(parents=True,exist_ok=True)
        with zipfile.ZipFile(apk,'w') as archive:
            archive.writestr('assets/studio-desktop.json',json.dumps(self.record['desktop']))
        program_contract.inspect_desktop(apk,self.record)
        self.record['desktop']['activity']['bindings']['show']='Other.exe'
        with self.assertRaises(ValueError):
            program_contract.inspect_desktop(apk,self.record)
        self.record.pop('desktop')
        with self.assertRaises(ValueError):
            program_contract.inspect_desktop(apk,self.record)

    def test_no_paths_commands_unapproved_presence_or_default_on(self):
        desktop = self.record['desktop']
        for field in ('../other','test;echo','x\n','https://invalid','C:\\Program.exe'):
            desktop['activity']['bindings']['show']=field
            with self.assertRaises(ValueError):
                program_contract.validate_desktop(self.record)
        desktop['activity']['bindings']['show']='Viewer.exe'
        self.record['settings']['fields'][0]['default']=True
        with self.assertRaises(ValueError):
            program_contract.validate_desktop(self.record)
        self.record['desktop']=dict(api=1,help='Test',presence=dict(reconnectSeconds=5))
        with self.assertRaises(ValueError):
            program_contract.validate_desktop(self.record)
