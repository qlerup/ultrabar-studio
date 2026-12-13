import unittest
from unittest.mock import patch
from live_interactions import Interactions
from desktop_live import field


class InteractionTests(unittest.TestCase):
    def setUp(self):
        self.state=Interactions()
        self.panel=dict(live=dict(swipe=True,desktop=dict(selection='items'),
                                  changes=dict(new=dict(enabled='notify',metric='latest'))),
                        notifications=dict(new=dict(title='New',message='Item in {source}',kind='info')))
        self.spec=dict(packageId='demo',widgetKey='card',packageSettings=dict(items='',notify=True))

    def observe(self, a, b=0, key='a', login='user', ready=True):
        return self.state.bind(key,self.spec,self.panel,ready)(
            login,[dict(name='Alpha',latest=a),dict(name='Beta',latest=b)],3,0)

    def test_increase_and_duplicate_cards(self):
        self.observe(2)
        self.observe(2,key='b')
        self.assertIsNone(self.state.next())
        self.observe(4,1)
        self.observe(4,1,key='b')
        self.assertEqual(self.state.next()['message'],'Item in Alpha, Beta')
        self.observe(3,1)
        self.observe(4,1)
        self.assertFalse(self.state.pending)

    def test_selection_initial_load_and_account(self):
        self.spec['packageSettings']['items']='alpha'
        self.observe(0,ready=False)
        self.observe(1)
        self.observe(1,2)
        self.observe(3,login='other')
        self.assertIsNone(self.state.next())
        self.observe(2)
        self.assertEqual(self.state.next()['message'],'Item in Alpha')

    def test_logout_clears_queued_notices(self):
        self.observe(1)
        self.observe(2)
        self.state.clear('a',self.spec)
        self.observe(5)
        self.assertIsNone(self.state.next())

    def test_disabled(self):
        self.spec['packageSettings']['notify']=False
        self.observe(1)
        self.observe(2)
        self.assertFalse(self.state.pending)

    def test_first_node_and_empty_connection(self):
        self.assertEqual(field({'nodes':[]},'nodes.0.number'),0)
        self.assertEqual(field({'nodes':[{'number':41}]},'nodes.0.number'),41)

    @patch('live_interactions.time.monotonic')
    def test_manual_wrap_and_auto_resume(self,clock):
        clock.return_value=1
        self.assertEqual(self.observe(1),0)
        for step,pos in [(-1,2),(1,0),(1,1),(4,1)]:
            self.state.turn(dict(widgetId='a',pageStep=step))
            self.assertEqual(self.observe(1),pos)
        clock.return_value=30
        self.assertEqual(self.observe(1),1)
        clock.return_value=32
        self.assertEqual(self.observe(1),0)
        callback=self.state.bind('a',self.spec,self.panel,True)
        callback('user',[],1,0)
        self.assertNotIn('a',self.state.positions)

