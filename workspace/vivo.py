"""One-button Vivo artwork packages and matching Core input registration."""
import copy,gzip,hashlib,io,json,re,struct,tarfile,time,uuid
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request,ProxyHandler,build_opener
from PIL import Image,ImageOps,ImageEnhance,ImageDraw,ImageChops
import bridge,widget_images,screen_sync
from library_icons import NoRedirect
from editor import EditError,clean

SERIAL=re.compile(r'[0-9A-F]{16}')
ARTWORK_DIR='/data/user/0/com.ultrabar.launch/cache/tgz'
UNREGISTERED='This VivoCube is not registered on CoreBAR. Open Overview → Add modules, select the VivoCube, then retry Deploy.'
CORE_UPLOAD_TIMEOUTS = {'timeout', 'write timeout', 'write update command success,update timeout'}

def validate(screens,profiles):
    if not isinstance(screens,dict) or len(screens)>32:raise EditError('Invalid Vivo screen settings.')
    modules={m['serialNo'] for p in profiles for m in p['module'] if m.get('productId')=='VIVO_CUBE'}
    for serial,value in screens.items():
        if not isinstance(serial,str) or not SERIAL.fullmatch(serial) or serial not in modules:raise EditError('Select a configured VivoCube for its screen image, or forget the unused draft picture under Draft & recovery tools.')
        if not isinstance(value,dict) or set(value)-{'image','clear','button','source'} or type(value.get('clear')) is not bool or type(value.get('button')) is not int or not 1<=value['button']<=255:raise EditError('Invalid Vivo screen image or button ID.')
        if value.get('source') not in ('custom','action','blank','default'):raise EditError('Invalid Vivo picture source.')
        if value['clear'] and value.get('image') is not None:raise EditError('A blank Vivo screen cannot include a picture.')
        if not value['clear'] and not re.fullmatch(r'[a-f0-9]{64}',str(value.get('image',''))):raise EditError('Choose a valid Vivo screen picture.')
        for profile in profiles:
            for module in profile['module']:
                if module['serialNo']!=serial:continue
                for slot in module['config']:
                    active=any(isinstance(slot.get(kind),dict) and slot[kind].get('actions') for kind in ('singleClick','doubleClick','longPress'))
                    if active and (value['clear'] or slot['keyCode']!=value['button']):raise EditError('This screen uses one full-screen button. Clear other button actions before replacing or clearing its artwork.')

def configuration(button):return dict(defaultLayer=1,layers=[dict(id=1,items=[dict(id=button,type=1)])])

def image_bytes(image):
    rgb=image.convert('RGB');pixels=bytearray()
    for red,green,blue in rgb.get_flattened_data():
        value=((red>>3)<<11)|((green>>2)<<5)|(blue>>3)
        pixels.extend((value>>8,value&255,255))
    return struct.pack('<II',5|(192<<10)|(192<<21),len(pixels))+pixels

def picture_canvas(raw):
    canvas=Image.new('RGB',(192,192),'black')
    if raw:
        with Image.open(io.BytesIO(raw)) as source:
            image=ImageOps.contain(source.convert('RGBA'),(192,192),Image.Resampling.LANCZOS)
            # Round the fitted image itself, including letterboxed pictures.
            # Supersampling keeps the exported RGB565 edge smooth on the Cube.
            scale=4;mask=Image.new('L',(image.width*scale,image.height*scale),0)
            ImageDraw.Draw(mask).rounded_rectangle((0,0,mask.width-1,mask.height-1),radius=min(image.size)*scale/8,fill=255)
            mask=mask.resize(image.size,Image.Resampling.LANCZOS)
            alpha=ImageChops.multiply(image.getchannel('A'),mask)
            canvas.paste(image,((192-image.width)//2,(192-image.height)//2),alpha)
    return canvas

def picture_png(raw):
    output=io.BytesIO();picture_canvas(raw).save(output,format='PNG');return output.getvalue()

STATIC = Path(__file__).parent/'static'

def portable_package(raw):
    # gzip's OS byte varies between Python/zlib builds. Studio writes a fixed
    # header with no optional fields or header CRC. Preserve every other byte.
    if len(raw) >= 18 and raw.startswith(b'\x1f\x8b\x08\x00') and raw[9] != 255:
        return raw[:9] + b'\xff' + raw[10:]
    return raw


def build_package(raw,button=101,pressed=None):
    canvas=picture_canvas(raw)
    pressed_canvas=picture_canvas(pressed) if pressed is not None else ImageEnhance.Brightness(canvas).enhance(.7)
    files={'config.json':json.dumps(configuration(button),separators=(',',':')).encode(),f'com_res{button}/default.bin':image_bytes(canvas),f'com_res{button}/pressed.bin':image_bytes(pressed_canvas)}
    result=io.BytesIO()
    with tarfile.open(fileobj=result,mode='w',format=tarfile.USTAR_FORMAT) as archive:
        for name,data in files.items():
            entry=tarfile.TarInfo(name);entry.size=len(data);entry.mode=0o644;archive.addfile(entry,io.BytesIO(data))
    return portable_package(gzip.compress(result.getvalue(),compresslevel=9,mtime=0))

def upload(server,target,serial,raw,stage=lambda message:None):
    port=server.adb('-s',target,'forward','tcp:0','tcp:8080')
    if not isinstance(port,str) or not port.isdigit() or not 1<=int(port)<=65535:raise EditError('Could not connect to Core’s Vivo artwork service.')
    try:
        boundary='StudioVivo'+uuid.uuid4().hex
        body=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{serial}.tgz"\r\nContent-Type: application/gzip\r\n\r\n'.encode()+raw+f'\r\n--{boundary}--\r\n'.encode())
        request=Request('http://127.0.0.1:'+port+'/upload?'+urlencode(dict(serialNo=serial)),data=body,headers={'Content-Type':'multipart/form-data; boundary='+boundary},method='POST')
        opener=build_opener(ProxyHandler({}),NoRedirect)
        # Core ends its update command after five seconds. Allow the module
        # bus to recover between explicit firmware timeouts.
        retry_delays = (1, 2, 4)
        for attempt in range(len(retry_delays) + 1):
            with opener.open(request,timeout=12) as response:
                result=json.loads(response.read(4097))
            if isinstance(result,dict) and result.get('state')==200:
                break
            reason = (result.get('msg') or result.get('message')) if isinstance(result,dict) else None
            if not isinstance(reason,str) or reason.strip().lower() not in CORE_UPLOAD_TIMEOUTS:
                detail = ' '.join(reason.split())[:160] if isinstance(reason, str) else ''
                detail = ' Core reported: ' + detail if detail else ''
                raise EditError(f'CoreBAR rejected the screen package for VivoCube {serial[-6:]}. The CoreBAR layout was not sent.{detail}')
            if attempt == len(retry_delays):
                raise EditError(f'VivoCube {serial[-6:]} did not confirm its screen package after {attempt + 1} attempts. The CoreBAR layout was not sent. Your draft is saved.')
            delay = retry_delays[attempt]
            stage(f'Waiting {delay}s before retrying VivoCube {serial[-6:]} (attempt {attempt + 2} of {len(retry_delays) + 1})...')
            time.sleep(delay)
        if not cached_package_matches(server,target,serial,raw):
            raise EditError('Saved Vivo artwork could not be verified. Your draft and backup are preserved.')
    except EditError:raise
    except (OSError,ValueError) as exc:raise EditError('Vivo screen update could not be confirmed. Its screen may already have changed; your draft and backup are preserved. Reconnect and retry Deploy.') from exc
    finally:server.adb('-s',target,'forward','--remove','tcp:'+port)

def cached_package_matches(server,target,serial,raw,*,existing=False):
    for name in (serial.lower(),serial):
        path=ARTWORK_DIR+'/'+name+'.tgz'
        size=server.adb('-s',target,'shell',f'if [ -f {path} ]; then stat -c %s {path}; else echo 0; fi')
        if size!=str(len(raw)):continue
        cached=server.adb('-s',target,'exec-out','cat',path,binary=True)
        # Only relax the comparison for previously acknowledged pictures.
        # A fresh upload must be read back byte for byte.
        if (portable_package(cached) if existing else cached)==raw:return True
    return False


def has_saved_picture(server,target,serial,replaceable):
    for name in dict.fromkeys((serial,serial.lower())):
        path=ARTWORK_DIR+'/'+name+'.tgz'
        size=server.adb('-s',target,'shell',f'if [ -f {path} ]; then stat -c %s {path}; else echo 0; fi')
        if size=='0':continue
        candidates=[data for data in replaceable if size==str(len(data))]
        if not candidates or portable_package(server.adb('-s',target,'exec-out','cat',path,binary=True)) not in candidates:return True
    return False


def artwork_inputs(profiles, screens):
    # The default pressed image depends on whether a profile assigns actions.
    auto_buttons = {}
    for profile in profiles:
        for module in profile['module']:
            serial = module['serialNo']
            if module.get('productId') != 'VIVO_CUBE' or (serial in screens and screens[serial].get('source')!='default'):
                continue
            buttons = [slot['keyCode'] for slot in module['config']
                       if any((slot.get(kind) or {}).get('actions') for kind in ('singleClick','doubleClick','longPress'))]
            auto_buttons.setdefault(serial, []).append(buttons)
    return [screens, auto_buttons]


def deploy(server,profiles,screens,target,stage=lambda message:None,persist=lambda:None,previous_screens=None,
           check_cache=True,registered=(),*,previous_profiles=None,uploads=None,checkpoint=lambda:None):
    if uploads is None:uploads={}
    # Avoid device access for ordinary deployments with no Vivo actions/artwork.
    modules=[m for p in profiles for m in p['module'] if m.get('productId')=='VIVO_CUBE']
    if not modules and not screens and not registered:return
    saved=server.adb('-s',target,'exec-out','cat',server.PREFERENCES,binary=True)
    data=server.parse_profiles(saved)
    backup=server.DATA_DIR/'backups'/(hashlib.sha256(saved).hexdigest()+'.xml');backup.parent.mkdir(parents=True,exist_ok=True)
    if not backup.exists():backup.write_bytes(saved)
    original=data.get('configuration',{});updated=clean(copy.deepcopy(original));endpoints={}
    for gateway in ('canGateway','meshGateway'):
        for endpoint in updated.get(gateway,{}).get('endpoints',[]):
            if endpoint.get('productId')=='VIVO_CUBE':endpoints[endpoint['serialNumber']]=endpoint
    validate(screens,profiles)
    buttons={}
    for module in modules:
        active=buttons.setdefault(module['serialNo'],set())
        active.update(slot['keyCode'] for slot in module['config']
                      if any((slot.get(kind) or {}).get('actions') for kind in ('singleClick','doubleClick','longPress')))
    planned=dict(screens)
    for serial in sorted(set(registered) | set(buttons)):
        value=screens.get(serial)
        if value and not value['clear'] and value['source']!='default':continue
        active=buttons.get(serial,set())
        if serial not in endpoints:
            if active or value:raise EditError(UNREGISTERED)
            continue
        if len(active)>1:continue
        button=value['button'] if value else next(iter(active),101)
        layout=(endpoints[serial].get('extraConfig') or {}).get('dataConfig')
        if layout and not value:
            items=[item for layer in layout.get('layers',[]) for item in layer.get('items',[])] if isinstance(layout,dict) else []
            if len(items)!=1 or type(items[0].get('id')) is not int:continue
            button=items[0]['id']
            if not 1<=button<=255 or active and button not in active:continue
            blank=build_package(None,button)
            legacy=build_package(widget_images.normalize((STATIC/'vivo-legacy.png').read_bytes()),button)
            default_raw=widget_images.normalize((STATIC/'vivo-default.png').read_bytes())
            alternate=build_package(default_raw,button,(STATIC/'vivo-no-actions.png').read_bytes() if active else None)
            replaceable=[blank,legacy,alternate]
            if serial in uploads:
                # A profile-less Cube may already have the staged default after a timeout.
                replaceable.append(build_package(default_raw,button,None if active else (STATIC/'vivo-no-actions.png').read_bytes()))
            if has_saved_picture(server,target,serial,replaceable):continue
        raw=(STATIC/'vivo-default.png').read_bytes()
        image=widget_images.store_picture(server,raw,source='default')
        planned[serial]=dict(image=image['sha256'],clear=False,button=button,source='default')
        if serial in buttons:screens[serial]=planned[serial]
    if not planned:return
    packages={}
    previous_buttons=artwork_inputs(previous_profiles or [],previous_screens or {})[1]
    for serial,value in planned.items():
        if serial not in endpoints:raise EditError(UNREGISTERED)
        registered_button = (endpoints[serial].get('extraConfig') or {}).get('dataConfig') == configuration(value['button'])
        confirmed = registered_button and previous_screens is not None and previous_screens.get(serial) == value
        default=value['source']=='default'
        if confirmed and not check_cache and not default and serial not in uploads:
            continue
        try:raw=None if value['clear'] else widget_images.read_picture(server,value['image'])
        except (OSError,ValueError) as exc:raise EditError('Vivo picture is missing. Upload it again before Deploy.') from exc
        pressed=(STATIC/'vivo-no-actions.png').read_bytes() if default and not buttons.get(serial) else None
        package=build_package(raw,value['button'],pressed)
        # Older interrupted deployments recorded no per-Cube result. The
        # default PNG alone cannot confirm a change to the pressed variant.
        if default and previous_profiles is not None and any(previous_buttons.get(serial,())) != bool(buttons.get(serial)):
            confirmed = False
        if serial in uploads:
            confirmed = registered_button and uploads[serial] == hashlib.sha256(package).hexdigest()
        if confirmed and cached_package_matches(server,target,serial,package,existing=True):continue
        packages[serial]=package
        extra=endpoints[serial].get('extraConfig') or {};extra['dataConfig']=configuration(value['button']);endpoints[serial]['extraConfig']=extra
        # Back up existing archives before vendor upload replaces its cache file.
        for name in (serial,serial.lower()):
            path=ARTWORK_DIR+'/'+name+'.tgz'
            size=server.adb('-s',target,'shell',f'if [ -f {path} ]; then stat -c %s {path}; else echo 0; fi')
            if isinstance(size,str) and size.isdigit() and 0<int(size)<=8*1024*1024:
                old=server.adb('-s',target,'exec-out','cat',path,binary=True)
                backup=server.DATA_DIR/'backups'/('vivo-'+serial+'-'+hashlib.sha256(old).hexdigest()+'.tgz');backup.parent.mkdir(parents=True,exist_ok=True)
                if not backup.exists():backup.write_bytes(old)
    persist()
    if not packages:return
    with screen_sync.pause_for_artwork(server,target):
        if updated!=clean(original):
            stage('Registering Vivo screen buttons on Core…')
            bridge.request(target,server.adb,server.ROOT,30300,updated)
            actual=server.parse_profiles(server.adb('-s',target,'exec-out','cat',server.PREFERENCES,binary=True)).get('configuration')
            if clean(actual)!=updated:raise EditError('Core did not save the Vivo button registration. No artwork was sent; retry Deploy.')
            # LineOS deliberately defers initEndpoints by 2000 ms after 30300.
            time.sleep(2.1)
            with bridge.Stream(target,server.adb,server.ROOT) as stream:
                for attempt in range(12):
                    states=stream.query(30730,[])
                    online={item['serialNo'] for item in states if item.get('online') is True}
                    if set(packages)<=online:break
                    if attempt==11:raise EditError('VivoCube did not reconnect after registering its button. Retry Deploy when it is online.')
                    time.sleep(.3)
        for serial,raw in packages.items():
            stage('Sending screen image to VivoCube '+serial[-6:]+'…')
            # Core stages a cache file even on a firmware timeout. Record the
            # attempt before sending and its digest only after ACK and readback.
            uploads[serial]=None
            checkpoint()
            upload(server,target,serial,raw,stage)
            uploads[serial]=hashlib.sha256(raw).hexdigest()
            checkpoint()
