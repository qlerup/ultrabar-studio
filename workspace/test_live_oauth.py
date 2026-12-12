import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from editor import EditError
import live_oauth as oauth


class OAuthTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'login.json'
        self.flow = oauth.DeviceFlow()
        self.config = dict(app='example', provider='github-device', repositoryField='repos')
        self.app = dict(slug='example',owner=dict(login='publisher'),permissions=dict(issues='read'),client_id='client')
        self.started = dict(device_code='private-device',user_code='CODE-1234',expires_in=900,interval=5)
        self.changed = Mock()
        self.github = self.mock('live_oauth.github')
        self.browser = self.mock('live_oauth.webbrowser.open')
        self.mock('live_oauth.protect').side_effect = lambda value, decrypt=False: value[::-1]

    def mock(self,name):
        p = patch(name)
        self.addCleanup(p.stop)
        return p.start()

    def action(self,name):
        return self.flow.action(self.path,self.config,'publisher',name,self.changed)

    def test_device_authorization(self):
        owner=dict(id=12,login='user')
        self.github.side_effect=[self.app,self.started,dict(error='authorization_pending'),dict(error='slow_down'),
            dict(access_token='private-access',refresh_token='private-refresh',expires_in=120),
            owner,dict(installations=[dict(id=123,account=owner,app_slug='example')]),
            dict(repositories=[dict(name='visible',owner=owner,archived=False),dict(name='old',owner=owner,archived=True)]),
            dict(access_token='renewed',refresh_token='rotated',expires_in=28800)]
        initial=self.action('start')
        self.browser.assert_called_once_with('https://github.com/login/device')
        self.assertEqual(initial['code'],'CODE-1234')
        self.assertNotIn('private',json.dumps(initial))
        self.action('poll')
        self.assertEqual(self.github.call_count,2)
        for i in range(3):
            self.flow.pending[self.path]['due']=0
            status=self.action('poll')
            if i==1:self.assertGreaterEqual(status['wait'],10)
        self.assertEqual(status,dict(login='user',installation=123,repositories=['visible']))
        self.assertNotIn('private', self.path.read_text())
        self.changed.assert_called_once()
        token,meta=self.flow.secret(self.path,self.config)
        self.assertEqual(token,b'renewed')
        self.assertEqual(meta['installation'],123)
        self.assertEqual(oauth.read(self.path,self.config)['refresh'],'rotated')
        self.assertNotIn('client_secret',self.github.call_args.kwargs)

    def test_cancel_deny_expire(self):
        self.github.side_effect=[self.app,self.started,self.app,self.started,dict(error='access_denied'),self.app,self.started]
        self.action('start')
        self.assertEqual(self.action('cancel'),{})
        self.action('start')
        self.flow.pending[self.path]['due']=0
        with self.assertRaises(EditError):self.action('poll')
        self.action('start')
        self.flow.pending[self.path]['expires']=0
        with self.assertRaises(EditError):self.action('poll')
        self.assertFalse(self.path.exists())
        self.changed.assert_not_called()

    def test_wrong_owner_and_write_permissions(self):
        for app in [dict(self.app,owner=dict(login='other')),dict(self.app,permissions=dict(issues='write'))]:
            self.github.return_value=app
            with self.assertRaises(EditError):self.action('start')
        self.browser.assert_not_called()

    def test_no_installation(self):
        self.github.side_effect=[dict(id=1,login='user'),dict(installations=[])]
        data=dict(token='example')
        oauth.catalog(data,self.config)
        self.assertEqual(data['installation'],0)
        self.assertEqual(data['repositories'],[])
