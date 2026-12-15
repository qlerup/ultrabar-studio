"""One reviewed APK may supply declarative templates for trusted native renderers."""
import json,zipfile
import program_contract
from studio_contract import requires_sound_settings, requires_settings_tabs, requires_notification_runtime, requires_press_feedback, requires_card_text_alignment

def validate(manifest,parse):
    program_contract.validate_desktop(manifest)
    if 'bundledWidgets' not in manifest:return []
    if manifest.get('type')!='corebar-app':raise ValueError('bundledWidgets requires a corebar-app package.')
    if tuple(map(int,manifest.get('compatibility',{}).get('minStudioVersion','0.0.0').split('.')))<(0,46,0):raise ValueError('Bundled native widgets require Studio 0.46.0+.')
    descriptor=manifest['bundledWidgets']
    if not isinstance(descriptor,dict):raise ValueError('bundledWidgets must be a widget.json object.')
    templates=parse(json.dumps(descriptor).encode())
    program_contract.require_version(templates, tuple(map(int, manifest['compatibility']['minStudioVersion'].split('.'))))
    if any('desktop' in w.get('studio',{}).get('live',{}) for w in templates):
        raise ValueError('Desktop sources require a standalone widget.')
    if any('live' in w.get('studio', {}) for w in templates) and tuple(map(int,manifest['compatibility']['minStudioVersion'].split('.'))) < (0,52,92):
        raise ValueError('Live widgets require Studio 0.52.92+.')
    if requires_card_text_alignment(templates) and tuple(map(int,manifest['compatibility']['minStudioVersion'].split('.'))) < (0,52,61):
        raise ValueError('Card text alignment requires Studio 0.52.61+.')
    if any(w.get('kind') == 'slideshow' for w in templates) and tuple(map(int,manifest['compatibility']['minStudioVersion'].split('.'))) < (0,52,84):
        raise ValueError('Slideshow widgets require Studio 0.52.84+.')
    if requires_sound_settings(templates) and tuple(map(int,manifest['compatibility']['minStudioVersion'].split('.'))) < (0,52,83):
        raise ValueError('Configurable event sounds require Studio 0.52.83+.')
    if requires_settings_tabs(templates) and tuple(map(int,manifest['compatibility']['minStudioVersion'].split('.'))) < (0,52,81):
        raise ValueError('Settings tabs require Studio 0.52.81+.')
    if requires_press_feedback(templates) and tuple(map(int,manifest['compatibility']['minStudioVersion'].split('.'))) < (0,52,60):
        raise ValueError('Widget press feedback requires Studio 0.52.60+.')
    if requires_notification_runtime(templates) and tuple(map(int, manifest['compatibility']['minStudioVersion'].split('.'))) < (0, 52, 35):
        raise ValueError('Widget notifications and bell sounds require Studio 0.52.35 or newer.')
    if any(preset.get('images') for w in templates for preset in w.get('studio', {}).get('presentation', {}).get('presets', [])) and tuple(map(int, manifest['compatibility']['minStudioVersion'].split('.'))) < (0,52,24):
        raise ValueError('Package image presets require Studio 0.52.24+.')
    if any(w.get('kind')=='scene' or 'sounds' in w.get('studio',{}) or 'expanded' in w.get('studio',{}).get('layout',{}) or any(isinstance(v,dict) for v in w.get('studio',{}).get('layout',{}).values()) for w in templates) and tuple(map(int, manifest['compatibility']['minStudioVersion'].split('.'))) < (0,52,23):
        raise ValueError('Package panels and sounds require Studio 0.52.23+.')
    if any('sideTemperatures' in preset.get('nozzleGrid', {}) for w in templates for preset in w.get('studio', {}).get('presentation', {}).get('presets', [])) and tuple(map(int, manifest['compatibility']['minStudioVersion'].split('.'))) < (0,52,22):
        raise ValueError('Side temperature boxes require Studio 0.52.22+.')
    if any('nozzleGrid' in preset for w in templates for preset in w.get('studio', {}).get('presentation', {}).get('presets', [])) and tuple(map(int, manifest['compatibility']['minStudioVersion'].split('.'))) < (0,52,21):
        raise ValueError('Nozzle grid dimensions require Studio 0.52.21+.')
    if any(w.get('studio', {}).get('api') == 2 for w in templates) and tuple(map(int, manifest['compatibility']['minStudioVersion'].split('.'))) < (0,52,18):
        raise ValueError('Package-defined widget settings require Studio 0.52.18+.')
    if any('splitFlap' in p for w in templates for p in w.get('studio', {}).get('presentation', {}).get('presets', [])) and tuple(map(int, manifest['compatibility']['minStudioVersion'].split('.'))) < (0, 52, 17):
        raise ValueError('Split-flap displays require Studio 0.52.17+.')
    if any('sizes' in w for w in templates) and tuple(map(int,manifest['compatibility']['minStudioVersion'].split('.')))<(0,52,0):
        raise ValueError('Widget sizes require Studio 0.52.0 or newer.')
    if any('studio' in w for w in templates) and tuple(map(int,manifest['compatibility']['minStudioVersion'].split('.')))<(0,49,0):
        raise ValueError('App-owned Studio panels require Studio 0.49.0 or newer.')
    if any(w['kind']=='bambu' for w in templates) and manifest.get('android',{}).get('packageId')!='dk.ultrabar.bambu':
        raise ValueError('The Bambu renderer requires its fixed dk.ultrabar.bambu companion.')
    return templates

def inspect_apk(path,manifest):
    program_contract.inspect_desktop(path,manifest)
    with zipfile.ZipFile(path) as archive:
        matches=[i for i in archive.infolist() if i.filename=='assets/ultrabar-widgets.json']
        if not matches and 'bundledWidgets' not in manifest:return None
        if len(matches)!=1 or matches[0].file_size>128*1024:raise ValueError('APK requires one bounded assets/widget.json descriptor.')
        descriptor=json.loads(archive.read(matches[0]))
        if 'bundledWidgets' in manifest and descriptor!=manifest['bundledWidgets']:raise ValueError('APK widget descriptor differs from its recorded bundle.')
        return descriptor
