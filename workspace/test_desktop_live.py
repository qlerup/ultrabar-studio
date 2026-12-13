import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import desktop_live as d
import live_widgets
from desktop_contract import validate


def source():
    origin='https://example.org/'
    return dict(clientId='public',deviceUrl=origin+'grant',verifyUrl=origin+'verify',
                tokenUrl=origin+'token',manageUrl=origin+'manage',queryUrl=origin+'query',
                query='query{viewer{name}}',account='viewer.name',collection='viewer.items',
                name='title',metrics={'open':'stats.value'},sum=['open'],pageSize=1,
                selection='ids',sort='order',active='active',
                labels={k:k for k in 'account connect switch disconnect all manage refresh'.split()})


class DesktopTest(unittest.TestCase):
    def test_contract(self):
        src=source()
        fields=[dict(key=k,type=t) for k,t in zip(['ids','order','active'],['string','choice','boolean'])]
        validate(src,fields)
        for override in [dict(tokenUrl='https://other.example/token'),dict(query='mutation{}'),
                         dict(queryUrl='http://example.org/query'),dict(selection='missing'),
                         dict(clientSecret='no'),dict(pageSize=0),dict(sum=['unknown'])]:
            with self.assertRaises(ValueError):
                validate(dict(src,**override),fields)

    def test_pages(self):
        def response(name,n,cursor):
            group=dict(nodes=[dict(title=name,stats=dict(value=n))],
                       pageInfo=dict(hasNextPage=bool(cursor),endCursor=cursor))
            return dict(data=dict(viewer=dict(name='me',items=group)))
        src=source()
        with patch.object(d,'fetch',side_effect=[response('A',0,'next'),response('B',4,None)]) as fetch:
            user,rows=d.collection(src,'test')
            self.assertEqual(fetch.call_args.kwargs['body']['variables']['after'],'next')
        self.assertEqual(d.page(src,{},user,rows,0)['rows'][0]['name'],'B')
        self.assertEqual(d.page(src,{},user,rows,1)['page'],'2 / 2')
        self.assertEqual(d.page(src,dict(ids='a'),user,rows,0)['total'],0)
        self.assertEqual(d.page(src,dict(active=True),user,rows,0)['count'],1)

    @patch.object(d.webbrowser,'open')
    @patch.object(d,'fetch')
    def test_login_without_device(self,fetch,browser):
        src=source()
        live=dict(desktop=src,interval=60)
        record=dict(type='corebar-widget',widgets=[dict(id='item',studio=dict(live=live))])
        self.assertTrue(live_widgets.binding({'pkg:pc':record},dict(packageId='pkg',widgetKey='item',kind='scene')))
        with tempfile.TemporaryDirectory() as tmp, patch.object(d,'protect',lambda b,*args:b[::-1]):
            s=d.Session(Path(tmp)/'session',live)
            self.assertEqual(s.sample({})['status'],'setup')
            fetch.assert_not_called()
            fetch.side_effect=[dict(verification_uri=src['verifyUrl'],user_code='ABC',device_code='private',expires_in=900),
                               dict(error='slow_down'),dict(access_token='secret',refresh_token='refresh',expires_in=60),
                               dict(access_token='replacement')]
            state=s.authorize('connect')
            browser.assert_called_once_with(src['verifyUrl'])
            self.assertEqual(state['code'],'ABC')
            self.assertNotIn('private',json.dumps(state))
            s.pending['next']=0
            s.authorize('poll')
            self.assertEqual(s.pending['interval'],10)
            s.pending['next']=0
            with patch.object(s,'schedule'):
                state=s.authorize('poll')
            self.assertTrue(state['saved'])
            self.assertNotIn('secret',json.dumps(state))
            with patch.object(d,'collection',return_value=('me',[])) as read:
                s.refresh(s.generation)
                read.assert_called_once_with(src,'replacement')
            self.assertEqual(s.sample({})['data']['login'],'me')
            self.assertFalse(s.authorize('disconnect')['saved'])
            self.assertEqual(s.sample({})['status'],'setup')

