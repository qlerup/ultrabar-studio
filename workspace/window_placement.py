"""Capture and replay a window placement on the monitor selected by the user."""
from contextlib import contextmanager
import ctypes
import os
from pathlib import Path
import tempfile
import threading
import time
import subprocess
import uuid
import json

from editor import EditError

if os.name == 'nt':
    import psutil
    import pywintypes
    import win32api
    import win32con as con
    import win32gui as gui
    import win32process

_launch_lock = threading.Lock()


def validate(layout):
    if not isinstance(layout, dict):
        raise EditError('Open the target and save its position first.')
    for field in ('monitor', 'display'):
        if not isinstance(layout.get(field), str) or not 1 <= len(layout[field]) <= 512:
            raise EditError('The saved display is invalid.')
    if type(layout.get('maximized')) is not bool or not isinstance(layout.get('rect'), list) or len(layout['rect']) != 4:
        raise EditError('The saved window placement is invalid.')
    x, y, w, h = layout['rect']
    if not all(type(i) is int and abs(i) <= 200000 for i in (x,y,w,h)) or min(w,h) <= 0:
        raise EditError('The saved window dimensions are invalid.')
    return layout


@contextmanager
def physical_pixels():
    change = ctypes.windll.user32.SetThreadDpiAwarenessContext
    change.restype = ctypes.c_void_p
    old = change(ctypes.c_void_p(-4))
    try:
        yield
    finally:
        if old:
            change(ctypes.c_void_p(old))


def monitor_info(handle):
    info = win32api.GetMonitorInfo(handle)
    try:
        identity = win32api.EnumDisplayDevices(info['Device'], 0, 1).DeviceID
    except pywintypes.error:
        identity = None
    return info, identity or info['Device']


def windows(executable):
    found = {}
    def visit(hwnd, unused):
        if not gui.IsWindowVisible(hwnd) or gui.GetWindow(hwnd, con.GW_OWNER) or not gui.GetWindowText(hwnd):
            return
        if gui.GetWindowLong(hwnd, con.GWL_EXSTYLE) & con.WS_EX_TOOLWINDOW:
            return
        try:
            pid = win32process.GetWindowThreadProcessId(hwnd)[1]
            proc = psutil.Process(pid)
            if os.path.normcase(proc.exe()) == os.path.normcase(executable):
                found[hwnd] = (pid, proc.create_time())
        except (psutil.Error, pywintypes.error):
            pass
    gui.EnumWindows(visit, None)
    return found


def browser_for(url):
    buf = ctypes.create_unicode_buffer(32768)
    count = ctypes.c_ulong(len(buf))
    if ctypes.windll.shlwapi.AssocQueryStringW(4096, 2, url.split(':',1)[0], 'open', buf, ctypes.byref(count)):
        raise EditError('Windows could not identify the default browser.')
    name = Path(buf.value).name.lower()
    if name not in ('chrome.exe','msedge.exe','brave.exe','vivaldi.exe','firefox.exe'):
        raise EditError('Website placement supports Edge, Chrome, Firefox, Brave and Vivaldi as the default browser.')
    return buf.value, '-new-window' if name == 'firefox.exe' else '--new-window'


def launch(action):
    if os.name != 'nt':
        raise EditError('Window placement requires Windows.')
    # Serialize launches so two Studio sequences cannot claim the same new window.
    with _launch_lock, tempfile.TemporaryDirectory(prefix='studio-window-') as tmp:
        marker = None
        if action['kind'] == 'url':
            exe, flag = browser_for(action['target'])
            marker = uuid.uuid4().hex
            page = Path(tmp)/'opening.html'
            url = json.dumps(action['target']).replace('<',r'\u003c')
            page.write_text(f'<title>{marker}</title><script>setTimeout(()=>location.replace({url}),2500)</script>',encoding='utf-8')
            args = [exe,flag,page.as_uri()]
        else:
            exe = action['target']
            args = [exe]
            if Path(exe).name.lower() in ('code.exe','code - insiders.exe'):
                args.append('--new-window')
        before = windows(exe)
        proc = subprocess.Popen(args, cwd=str(Path(exe).parent))
        deadline = time.monotonic()+12
        while time.monotonic() < deadline:
            current = windows(exe)
            matches = [h for h in current if h not in before]
            if marker:
                matches = [h for h in matches if marker in gui.GetWindowText(h)]
            elif any(current[h][0] == proc.pid for h in matches):
                matches = [h for h in matches if current[h][0] == proc.pid]
            elif not matches and len(current)==1 and proc.poll() is not None and proc.returncode==0:
                matches = [h for h in current if h == gui.GetForegroundWindow()]
            if len(matches)==1:
                hwnd=matches[0]
                return (exe, hwnd, current[hwnd])
            time.sleep(.1)
    raise EditError('Studio could not identify one exact window for this launch.')


def checked_window(ref):
    exe, hwnd, process = ref
    if windows(exe).get(hwnd) != process:
        raise EditError('The opened window has closed. Open the target again.')
    return hwnd


def capture(ref):
    hwnd = checked_window(ref)
    with physical_pixels():
        if gui.IsIconic(hwnd):
            raise EditError('Restore the window before saving its position.')
        info, identity = monitor_info(win32api.MonitorFromWindow(hwnd,2))
        left,top,right,bottom = gui.GetWindowRect(hwnd)
        x,y = info['Work'][:2]
        return dict(monitor=identity,display=info['Device'],rect=[left-x,top-y,right-left,bottom-top],
                    maximized=gui.GetWindowPlacement(hwnd)[1]==con.SW_SHOWMAXIMIZED)


def apply(ref, layout):
    validate(layout)
    hwnd = checked_window(ref)
    with physical_pixels():
        for handle, _, _ in win32api.EnumDisplayMonitors():
            info, identity = monitor_info(handle)
            if identity == layout['monitor']:
                break
        else:
            raise EditError('The saved monitor is disconnected.')
        x,y,w,h = layout['rect']
        left,top=info['Work'][:2]
        gui.ShowWindow(hwnd,con.SW_RESTORE)
        gui.SetWindowPos(hwnd,0,left+x,top+y,w,h,con.SWP_NOZORDER|con.SWP_NOACTIVATE)
        if layout['maximized']:
            gui.ShowWindow(hwnd,con.SW_MAXIMIZE)
