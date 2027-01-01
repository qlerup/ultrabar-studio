import tempfile
import unittest
from pathlib import Path

import numpy as np
import soundfile as sf
from unittest.mock import patch
from audio_mixer import Mixer, decode


class OfflineTests(unittest.TestCase):
    def test_mix(self):
        m = Mixer()
        mic = np.full((4, 1), .25, np.float32)
        out = np.empty((4, 2), np.float32)
        monitor = np.empty_like(out)
        clip = np.full((6, 2), .5, np.float32)
        m.play(clip)
        m.render(mic, out, monitor, clip_gain=1)
        np.testing.assert_equal(out, .75)
        np.testing.assert_equal(monitor, .5)
        m.render(mic, out, monitor, clip_gain=1)
        np.testing.assert_equal(out[2:], .25)
        np.testing.assert_equal(monitor[2:], 0)
        m.play(clip)
        m.render(mic, out, monitor, clip_gain=2)
        np.testing.assert_equal(out, 1)
        m.stop()
        m.render(mic, out, monitor)
        np.testing.assert_equal(out, .25)
        np.testing.assert_equal(monitor, 0)

    def test_decode(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.mp3"
            sf.write(path, np.zeros(4410, np.float32), 44100)
            data = decode(path)
            self.assertEqual(data.shape, (4800, 2))
            self.assertEqual(data.dtype, np.float32)

    def test_long_library_playback_and_progress(self):
        import time
        import audio_library
        from local_audio import Playback
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            directory = root / 'audio'
            sf.write(root/'long.wav', np.full(44100*61, .25, np.float32), 44100)
            folder = audio_library.store(directory, tmp, '.folder')
            items = [dict(name=name, file='long.wav', folder=folder) for name in ('A','B','C')]
            board = audio_library.store(directory, dict(items=items), '.board')
            audio = dict(clips={'a':[], 'b':[]}, stop=[], library=dict(previous=[], next=[], home=[],
                         swipe=True, progress=dict(color='#58E6C6',opacity=35,radius=12)))
            pages = audio_library.Pages(directory, dict(a='board:'+board,b=''), audio)
            mixer = Mixer()
            player = Playback(root)
            player.cards['one'] = pages.pads, mixer, pages, 1
            def press(index):
                player.event(dict(widgetId='one', index=index, audioToken=pages.pads['token']))
            def progress():
                return player.progress()[pages.pads['token']]
            out = np.empty((480,2),np.float32)
            mic, monitor = np.zeros_like(out), np.empty_like(out)
            press(1)
            first = mixer.stream
            mixer.render(mic,out,monitor)
            self.assertEqual(progress()['played'],480)
            self.assertEqual(progress()['index'],1)
            press(4)
            self.assertFalse(player.progress())
            press(3)
            self.assertEqual(progress()['index'],1)
            press(2)
            self.assertTrue(first.closed.is_set())
            self.assertEqual(progress()['index'],2)
            press(0)
            self.assertFalse(player.progress())
            mixer.render(mic,out,monitor)
            self.assertFalse(out.any())
            press(1)
            stream = mixer.stream
            deadline = time.monotonic()+10
            while time.monotonic()<deadline:
                before = stream.played
                mixer.render(mic,out,monitor)
                if mixer.clip is None:
                    break
                if before == stream.played:
                    time.sleep(.001)
            self.assertIsNone(mixer.clip)
            self.assertFalse(stream.error)
            self.assertEqual(stream.played,48000*61)
            self.assertFalse(player.progress())
            player.close()

    def test_detect_audio_by_content(self):
        with tempfile.TemporaryDirectory() as folder:
            signal = np.sin(np.arange(4410) * .1).astype(np.float32) * .4
            for ext, other in ((".wav", ".MP3"), (".mp3", ".WAV")):
                with self.subTest(ext=ext):
                    path = Path(folder) / ("sample" + ext)
                    sf.write(path, signal, 44100)
                    expected = decode(path)
                    self.assertGreater(np.max(np.abs(expected)), .1)
                    np.testing.assert_array_equal(decode(path.rename(path.with_suffix(other))), expected)

    def test_reject_unsupported_audio(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.mp3"
            for fmt, channels in (("FLAC", 1), ("WAV", 3)):
                sf.write(path, np.zeros((4800, channels)), 48000, format=fmt)
                with self.assertRaises(ValueError):
                    decode(path)
            path.write_bytes(b"not audio")
            with self.assertRaises((ValueError, RuntimeError)):
                decode(path)

    @patch("sys.platform", "win32")
    def test_virtual_route(self):
        from contextlib import nullcontext
        from unittest.mock import Mock
        from audio_routing import route
        driver = Mock()
        driver.query_devices.side_effect = lambda i, d: dict(
            hostapi=0, name=["Mic", "CABLE Input (VB-Audio Virtual Cable)", "Headset"][i])
        driver.query_hostapis.return_value = {"name": "Windows WASAPI"}
        driver.Stream.return_value = nullcontext()
        driver.OutputStream.return_value = nullcontext()
        mixer = Mixer()
        with self.assertRaises(ValueError), route(mixer, 0, 2, driver=driver):
            pass
        driver.Stream.assert_not_called()
        with route(mixer, 0, 1, 2, driver=driver):
            mixer.play(np.full((480, 2), .5, np.float32))
            out = np.empty((480, 2), np.float32)
            mic = np.full((480, 1), .25, np.float32)
            driver.Stream.call_args.kwargs["callback"](mic, out, 480, None, None)
            np.testing.assert_allclose(out, .575)
            driver.OutputStream.call_args.kwargs["callback"](out, 480, None, None)
            np.testing.assert_allclose(out, .325)

    def test_import_and_trigger(self):
        import io
        import sys
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import Mock
        from flask import Flask
        import local_audio
        driver = Mock()
        devices = [dict(hostapi=0, name="CABLE Input (VB-Audio Virtual Cable)",
                                                   max_input_channels=0, max_output_channels=2)]
        driver.query_devices.side_effect = lambda *args: devices[args[0]] if args else devices
        driver.query_hostapis.return_value = dict(name="Windows WASAPI")
        driver.OutputStream.return_value = nullcontext()
        with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, sounddevice=driver):
            server = SimpleNamespace(app=Flask(__name__), DATA_DIR=Path(folder))
            local_audio.register(server)
            client = server.app.test_client()
            dest = client.get('/api/audio/devices').json['output'][0]['id']
            raw = io.BytesIO()
            sf.write(raw, np.full(4800,.25,np.float32),48000,format='MP3')
            raw.seek(0)
            response = client.post('/api/audio/clips',data={'clip':(raw,'One.mp3')})
            self.assertEqual(response.status_code,200)
            clip = response.json['value']
            self.assertTrue(clip.endswith('|One'))
            audio = dict(clips={'a':[0,0,500,500]},stop=[500,0,500,500],
                         microphone='mic',output='out',monitor='mon',voiceGain='v',clipGain='c')
            settings = dict(a=clip,mic='',out=dest,mon='',v=100,c=70)
            specs = {'one':dict(_program=dict(audio=audio),packageSettings=settings)}
            widgets = {'one':{}}
            player = local_audio.Playback(Path(folder))
            player.sync(specs,widgets)
            self.assertFalse(player.error,player.error)
            driver.Stream.assert_not_called()
            self.assertNotIn(clip,str(widgets))
            token = widgets['one']['_audioPads']['token']
            out = np.empty((480,2),np.float32)
            callback = driver.OutputStream.call_args.kwargs['callback']
            for index,nonce,active in [(1,'stale',False),(-1,token,False),(1,token,True),(0,token,False)]:
                player.event(dict(widgetId='one',index=index,audioToken=nonce))
                callback(out,480,None,None)
                self.assertEqual(bool(np.any(out)),active)
            player.close()
            self.assertFalse(player.cards)


class SetupTests(unittest.TestCase):
    def test_setup_requires_windows_package_binding_and_no_existing_route(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import Mock
        from flask import Flask
        import cable_setup
        server = SimpleNamespace(app=Flask(__name__))
        cable_setup.register(server)
        client = server.app.test_client()
        path = '/api/audio/setup'
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        server.DATA_DIR = Path(folder.name)
        server.store = Mock()
        server.store.records.return_value = {}
        body = dict(packageId='example',widgetKey='clips',trigger='firstOpen')
        with patch.dict(sys.modules, sounddevice=Mock()), patch('local_audio.endpoints') as devices, \
                patch.object(cable_setup,'download') as download, patch.object(cable_setup,'launch') as launch:
            with patch.object(sys,'platform','linux'):
                self.assertEqual(client.post(path,json=body).status_code,400)
            with patch.object(sys,'platform','win32'):
                self.assertEqual(client.post(path,json={}).status_code,400)
                self.assertEqual(client.post(path,json=dict(body,url='ignored')).status_code,400)
                self.assertEqual(client.post(path,json=body).status_code,403)
                setup = dict(provider='vb-cable-46',trigger='manual')
                widget = dict(id='clips',studio=dict(program=dict(pc=dict(audio=dict(setup=setup)))))
                server.store.records.return_value = {'example:pc':dict(widgets=[widget])}
                self.assertEqual(client.post(path,json=body).status_code,403)
                setup['trigger'] = 'firstOpen'
                devices.return_value = {'output':[{}]}
                self.assertEqual(client.post(path,json=body).status_code,409)
                download.assert_not_called()
                devices.return_value = {'output':[]}
                download.return_value = b'x'*cable_setup.SIZE
                self.assertEqual(client.post(path,json=body).status_code,502)
                launch.assert_not_called()
                self.assertFalse(client.post(path,json=body).json['opened'])
                download.assert_called_once()
                body['trigger'] = 'manual'
                with patch.object(cable_setup,'prepare',return_value='mock'):
                    self.assertTrue(client.post(path,json=body).json['opened'])
                    launch.assert_called_once_with('mock')
                    exc=OSError()
                    exc.winerror=1223
                    launch.side_effect=exc
                    (server.DATA_DIR / 'audio' / 'vb-cable-46.requested').unlink()
                    body['trigger'] = 'firstOpen'
                    self.assertEqual(client.post(path,json=body).status_code,409)
                    self.assertFalse(client.post(path,json=body).json['opened'])
                    self.assertEqual(launch.call_count,2)


class LibraryTests(unittest.TestCase):
    def test_local_library(self):
        import audio_library
        from types import SimpleNamespace
        from flask import Flask
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sf.write(root/'test.WAV', np.zeros(4800, np.float32), 48000, format='WAV')
            (root/'ignore.txt').touch()
            server = SimpleNamespace(app=Flask(__name__), DATA_DIR=root, audio_folder_picker=lambda:[tmp])
            audio_library.register(server)
            client = server.app.test_client()
            values = ['a'*64+'|Imported', '']
            def send(action, **kw):
                result = client.post('/api/audio/library', json=dict(action=action, values=values, **kw))
                self.assertEqual(result.status_code, 200, result.json)
                if 'value' in result.json:
                    values[0] = result.json['value']
                return result.json
            self.assertEqual(send('choose')['files'], ['test.WAV'])
            self.assertEqual(send('group', name='FX')['board']['items'][0]['name'], 'Imported')
            for i in range(25):
                send('add', file='test.WAV', group=1)
            send('rename', group=1, index=0, name='Bell')
            send('move', group=1, index=0, at=1)
            audio = dict(clips={'a':[], 'b':[]}, stop=[], library=dict(previous=[], next=[], home=[], swipe=True))
            pages = audio_library.Pages(root/'audio', dict(zip(audio['clips'],values)), audio)
            self.assertNotIn(tmp, str(pages.pads))
            token = pages.pads['token']
            pages.select(2)
            self.assertNotEqual(token, pages.pads['token'])
            self.assertEqual(pages.labels['audioGroup'], 'FX')
            self.assertEqual(pages.labels['b'], '|Bell')
            self.assertEqual(decode(pages.select(2)).shape, (4800,2))
            pages.select(pages.pads['next'])
            self.assertEqual(pages.labels['audioPage'], '2 / 13')
            pages.select(pages.pads['previous'])
            self.assertEqual(pages.labels['audioPage'], '1 / 13')
            pages.select(5)
            self.assertEqual(pages.labels['a'], '|Imported')
            self.assertNotIn('next', pages.pads)
            send('move', group=1, target=-1, index=0)
            for option in ({}, {'swipe': False}):
                nav = dict(previous=[], next=[], home=[], **option)
                buttons = audio_library.Pages(root/'audio', dict(zip(audio['clips'],values)), dict(audio, library=nav))
                self.assertNotIn('next', buttons.pads)
                self.assertNotIn('previous', buttons.pads)
                buttons.select(4)
                self.assertEqual(buttons.labels['audioPage'], '2 / 2')
                buttons.select(3)
                buttons.select(2)
                self.assertNotIn('next', buttons.pads)
                self.assertNotIn('previous', buttons.pads)
            root_pages = audio_library.Pages(root/'audio', dict(zip(audio['clips'],values)), audio)
            root_pages.select(root_pages.pads['previous'])
            self.assertEqual(root_pages.labels['audioPage'], '2 / 2')
            root_pages.select(root_pages.pads['next'])
            self.assertEqual(root_pages.labels['audioPage'], '1 / 2')
            self.assertEqual(len(send('remove', index=1)['board']['items']),26)
            for name in ['../test.WAV', 'ignore.txt', str(root/'test.WAV')]:
                self.assertEqual(client.post('/api/audio/library', json=dict(
                    action='add', values=values, file=name)).status_code,400)
