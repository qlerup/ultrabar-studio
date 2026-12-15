"""Offline contract, upgrade and media checks. No user photos or device required."""
import copy
import io
import json
import unittest

from PIL import Image

import package_program as program
import store
import studio_contract
import widget_images
import widget_scene


def album():
    return dict(api=2, sources={'photos': 'local.photos'}, settings=dict(api=1, fields=[
        dict(key='photos', type='string', label='Images', default='', maxLength=2048),
        dict(key='period', type='integer', label='Period', default=6, min=3, max=60, step=1),
        dict(key='style', type='choice', label='Style', default='first',
             options=[dict(value='first', label='Blend'), dict(value='second', label='Cut')])]),
        program=dict(api=1, pc=dict(album=dict(fit='cover', order='listed', removeLabel='Remove')),
                     core=dict(sequence=dict(intervalSeconds='$period', effect='$style', effects={
                         'first': dict(durationMs=800, easing='smooth', incoming=[[0,0,1,0,0],[1,1,1,0,0]]),
                         'second': None}))))


def install(panel, kind='slideshow'):
    template = dict(id='sample', name='Example', kind=kind, studio=panel)
    widgets = store.widget_package(json.dumps(dict(widgetApi=1, runtime='studio-native-v1', widgets=[template])).encode())
    return {'pkg:pc': dict(id='pkg', widgets=widgets)}


class ProgramTests(unittest.TestCase):
    def setUp(self):
        self.panel = album()
        self.seq = self.panel['program']['core']['sequence']
        self.photos = 'a' * 64 + ',' + 'b' * 64

    def card(self, **settings):
        return dict(kind='slideshow', packageId='pkg', widgetKey='sample',
                    packageSettings=dict(photos=self.photos, **settings))

    def test_existing_album_and_package_only_upgrade(self):
        card = self.card()
        original = copy.deepcopy(card)
        ids = {'one': card}
        studio_contract.apply_installed_settings(ids, install(self.panel))
        self.assertEqual(card['_sequence']['intervalMs'], 6000)
        self.assertEqual(card['_sequence']['effect']['durationMs'], 800)
        self.assertEqual(card['packageSettings']['photos'], self.photos)
        self.seq['effects']['first'].update(durationMs=1270, easing='linear',
                                            incoming=[[0,1,1,1,0],[.5,1,1,.4,0],[1,1,1,0,0]])
        studio_contract.apply_installed_settings(ids, install(self.panel))
        self.assertEqual(card['_sequence']['effect'], self.seq['effects']['first'])
        self.assertEqual(card['packageSettings']['photos'], original['packageSettings']['photos'])

    def test_slots_are_shared_by_encoding_without_mutating_saved_album(self):
        cards = {'one': self.card(), 'two': self.card(period=12,style='second')}
        studio_contract.apply_installed_settings({'one': cards['one']}, install(self.panel))
        self.panel['program']['pc']['album'].update(order='reverse', fit='contain')
        studio_contract.apply_installed_settings({'two': cards['two']}, install(self.panel))
        first = cards['one']
        second = cards['two']
        saved = second['packageSettings']
        self.assertIsNone(second['_sequence']['effect'])
        self.assertEqual(second['_sequence']['intervalMs'], 12000)
        sources = program.media(cards)
        self.assertEqual(len(sources), 4)
        self.assertEqual(first['packageSettings']['photos'], self.photos)
        self.assertEqual(saved['photos'], self.photos)
        self.assertEqual([sources[key] for key in second['packageSettings']['photos'].split(',')],
                         [('b'*64,'contain'), ('a'*64,'contain')])

    def test_only_installed_program_can_supply_runtime_data(self):
        card = self.card()
        card.update(_sequence={'intervalMs': 1}, _program={'values': []}, _feedback={'holdMs': 0})
        studio_contract.apply_installed_settings({'id':card}, {})
        self.assertFalse(any(k.startswith('_') for k in card))
        del self.panel['program']
        studio_contract.apply_installed_settings({'id':card}, install(self.panel))
        self.assertNotIn('_sequence', card)
        self.assertEqual(len(program.media({'id':card})), 2)

    def test_invalid_keyframes_and_setting_types_rejected(self):
        effect = self.seq['effects']['first']
        for field, value in [('incoming', []), ('incoming', [[0,0,1,0,0],[1,1,1,2,0]]),
                             ('incoming', [[0,0,1,0,0],[0,0,1,0,0],[1,1,1,0,0]]),
                             ('incoming', [[0,0,1,0,float('nan')],[1,1,1,0,0]]),
                             ('outgoing', [[0,1,1,0,0],[1,1,8,0,0]]), ('durationMs', 3000),
                             ('durationMs', True), ('easing', 'script')]:
            self.seq['effects']['first'] = dict(effect, **{field:value})
            with self.subTest(field=field,value=value), self.assertRaises(ValueError):
                install(self.panel)
        self.seq['effects']['first'] = effect
        for key, value in [('intervalSeconds', '$style'), ('effect', '$photos'), ('command','test')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                data = copy.deepcopy(self.panel)
                data['program']['core']['sequence'][key] = value
                install(data)

    def test_minimum_version_and_local_album_restrictions(self):
        records = install(self.panel)
        widgets = records['pkg:pc']['widgets']
        with self.assertRaisesRegex(store.StoreError, '0.52.95'):
            store.require_widget_version(widgets, dict(compatibility=dict(minStudioVersion='0.52.94')))
        for photos in ('', 'a'*64, self.photos):
            card = self.card()
            card['packageSettings']['photos'] = photos
            self.assertEqual(len(program.media({'id':card})), len(photos.split(',')) if photos else 0)
        with self.assertRaises(ValueError):
            program.media({'id': dict(kind='slideshow',packageSettings={'photos':'not-a-photo'})})

    def test_contain_and_cover(self):
        image = io.BytesIO()
        Image.new('RGBA',(300,80),'red').save(image,'PNG')
        for fit, red in [('cover',True), ('contain',False)]:
            jpeg = widget_images.compact_slide(image.getvalue(),fit)
            self.assertLessEqual(len(jpeg), 24*1024)
            with Image.open(io.BytesIO(jpeg)) as result:
                self.assertEqual(result.size,(260,240))
                self.assertEqual(result.getpixel((130,8))[0] > 220, red)
                self.assertGreater(result.getpixel((130,120))[0],220)

    def test_bindings_can_change_without_a_host_update(self):
        panel = dict(api=2, layout={size:[dict(op='text', box=[0,0,100,30],text='@reading')]
                                  for size in ('small','large')},
                     program=dict(api=1,pc=dict(values=[
                         ['n',['round','@metrics.cpu']],
                         ['reading',['if',['number','@values.n'],['concat','@values.n','%'],'N/A']]])))
        card = dict(kind='scene',packageId='pkg',widgetKey='sample')
        def render(value):
            studio_contract.apply_installed_settings({'id':card},install(panel,'scene'))
            return widget_scene.readings(card,dict(cpu=value),{},'',0,False)['reading']
        self.assertEqual(render(23.8),'24%')
        self.assertEqual(render(None),'N/A')
        panel['program']['pc']['values'][1][1] = ['concat','Load ', '@values.n']
        self.assertEqual(render(23.8),'Load 24')
        for bad in (['run','echo'], '@values.reading', '@printer.secret', '@settings.'+'x'*300):
            panel['program']['pc']['values'][1][1] = bad
            with self.assertRaises(ValueError):
                render(23.8)

    def test_offline_and_invalid_numeric_sources_are_safe(self):
        for expression in (['div',1,0],['round',1,1000000000],['fixed',False,0],
                           ['rgb','bad'],['floor',float('inf')],['sub','absent',4]):
            self.assertIsNone(program.evaluate(expression,{}))
        self.assertEqual(program.evaluate(['concat','a'*256,'b'*256],{}),'a'*256)
