from copy import deepcopy
import unittest
from editor import EditError
from native_widgets import specifications, check_lineos


def card(key,drive):
    return dict(id='studio_native_'+key*32,type='PC_CONTROL',param=dict(payload=dict(action='studioNative',params=dict(kind='disk',drive=drive,accent='#94d9bb'))))


class NativeWidgetTests(unittest.TestCase):
    def test_widget_forward_survives_transport_loss_and_port_reuse(self):
        from unittest.mock import Mock
        from native_widgets import widget_forward
        server = Mock()
        server.DeviceError = RuntimeError
        server.adb.side_effect = ['core tcp:1234 tcp:27042']
        self.assertEqual(widget_forward(server, 'core', '1234'), '1234')
        server.adb.side_effect = ['', '']
        self.assertEqual(widget_forward(server, 'core', '1234'), '1234')
        server.adb.assert_called_with('-s', 'core', 'forward', '--no-rebind', 'tcp:1234', 'tcp:27042')
        server.adb.side_effect = ['other tcp:1234 tcp:27042', RuntimeError('busy'), '4321']
        self.assertEqual(widget_forward(server, 'core', '1234'), '4321')
        server.adb.assert_called_with('-s', 'core', 'forward', 'tcp:0', 'tcp:27042')

    def test_folder_preview_order_limit_and_return_destination(self):
        target = 'studio_folder_' + 'b' * 32
        folder, back = card('a','all'), card('b','all')
        folder['param']['payload']['params'].update(kind='folder', target=target)
        back['param']['payload']['params'].update(kind='folderBack', target='root')
        children = [dict(type='TIME', id=str(i), name='Clock '+str(i)) for i in range(6)]
        profiles = [dict(id='root',homeData=[folder]),dict(id=target,homeData=[back,*children])]
        spec = specifications(profiles)[folder['id']]
        self.assertEqual([child['id'] for child in spec['children']], ['0','1','2','3'])
        back['param']['payload']['params']['target'] = target
        with self.assertRaises(EditError):
            specifications(profiles)

    def test_cover_percent_uses_measured_position_and_handles_unavailable(self):
        from widget_scene import readings
        for state, pos, expected in [('open', 42, '42%'), ('closed', 0, '0%'), ('open', 100, '100%'),
                                     ('unavailable', 74, '—'), ('open', None, '—')]:
            row = dict(domain='cover', state=state, attributes={'current_position': pos})
            values = readings(dict(kind='homeassistant',haState=row),{}, {},'Blind',0,False)
            self.assertEqual(values['coverPercent'], expected)

    def test_package_title_typography_is_shared(self):
        from widget_scene import make
        spec=dict(kind='cpu')
        for size in ('small','large'):
            old={size:[dict(op='text',box=[0,80,70,18],text='@title',font=8)]}
            panel={size:dict(elements=[dict(op='text',box=[0,420,100,120],text='{values.title}',size=36)])}
            self.assertEqual(make(old,size,spec,{}, {},'Display name',0)['png'],
                             make(panel,size,spec,{}, {},'Display name',0)['png'])

    def test_bambu_card_uses_its_display_name(self):
        from widget_scene import readings
        for fresh in (True, False):
            printer = dict(name='Megamind', fresh=fresh)
            for title in ('Hej', ''):
                with self.subTest(fresh=fresh, title=title):
                    values = readings({'kind': 'bambu'}, {}, printer, title, 0, False)
                    self.assertEqual(values['title'], title)

    def test_partial_runtime_is_replaced_only_after_verification(self):
        from unittest.mock import Mock
        from native_widgets import install_runtime, RUNTIME, RUNTIME_SHA
        for digest in ('incomplete', RUNTIME_SHA):
            server = Mock()
            server.DeviceError = RuntimeError
            server.adb.side_effect = ['partial', '', digest, '', '']
            if digest == RUNTIME_SHA:
                install_runtime(server, 'core', 'local-file')
            else:
                with self.assertRaises(EditError):
                    install_runtime(server, 'core', 'local-file')
            calls = server.adb.call_args_list
            staged = calls[1].args[-1]
            self.assertNotEqual(staged, RUNTIME)
            self.assertEqual(calls[1].kwargs['timeout'], 60)
            self.assertEqual(any(c.args[-3:] == ('mv', staged, RUNTIME) for c in calls), digest == RUNTIME_SHA)
            self.assertEqual(calls[-1].args[-3:], ('rm', '-f', staged))

    def test_supported_active_lineos_versions(self):
        for version in ('1.0.8','1.0.9'):
            self.assertEqual(check_lineos('Packages:\n  versionName='+version+'\nHidden system packages:\n versionName=1.0.3'),version)

    def test_old_hidden_package_cannot_bypass_compatibility(self):
        for version in ('1.0.80','1.0.10','1.1.0','unknown'):
            with self.assertRaises(EditError):
                check_lineos('Packages:\n versionName='+version+'\nHidden system packages:\n versionName=1.0.8')
        with self.assertRaises(EditError):check_lineos('No package found')

    def test_per_widget_drive_sources_survive(self):
        rows=[dict(homeData=[card('a','C:\\'),card('b','D:\\'),card('c','all')])]
        result=specifications(rows)
        self.assertEqual([s['drive'] for s in result.values()],['C:\\','D:\\','all'])

    def test_legacy_cards_do_not_get_native_renderers(self):
        self.assertEqual(specifications([dict(homeData=[dict(type='STORAGE',id='original')])]),{})

    def test_bad_data_is_rejected_before_native_code(self):
        for field,value in [('drive','../../private'),('drive',None),('kind','shell'),('accent','red')]:
            widget=card('a','C:\\');widget['param']['payload']['params'][field]=value
            with self.subTest(field=field,value=value),self.assertRaises(EditError):
                specifications([dict(homeData=[widget])])

    def test_profile_id_collision_cannot_change_sensor(self):
        first=card('a','C:\\');second=deepcopy(first);second['param']['payload']['params']['drive']='D:\\'
        with self.assertRaises(EditError):specifications([dict(homeData=[first]),dict(homeData=[second])])

    def test_wrong_native_id_is_rejected(self):
        widget=card('a','all');widget['id']='stock'
        with self.assertRaises(EditError):specifications([dict(homeData=[widget])])

    def test_background_and_text_colors_are_independent(self):
        first=card('a','C:\\');first['bgColor']='#f2f4f0';first['param']['payload']['params']['textColor']='#172421'
        second=card('b','D:\\')
        result=specifications([dict(homeData=[first,second])])
        self.assertEqual(result[first['id']]['background'],'#f2f4f0')
        self.assertEqual(result[first['id']]['textColor'],'#172421')
        self.assertEqual(result[second['id']]['background'],'#192325')

    def test_invalid_text_color_is_rejected(self):
        widget=card('a','all');widget['param']['payload']['params']['textColor']='invalid'
        with self.assertRaises(EditError):specifications([dict(homeData=[widget])])


if __name__=='__main__':unittest.main()
