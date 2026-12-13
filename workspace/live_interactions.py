"""Transient state for deployed desktop widgets only. Previews never post banners."""
import threading
import time


class Interactions:
    def __init__(self):
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.positions = {}
        self.baselines = {}
        self.pending = {}
        self.sent = {}
        self.next_banner = 0

    def turn(self, event):
        if not isinstance(event,dict):
            return
        key, step = event.get('widgetId'), event.get('pageStep')
        if not isinstance(key,str) or type(step)!=int or step not in (-1,1):
            return
        with self.lock:
            if key not in self.positions:
                return
            pos, count, _ = self.positions[key]
            self.positions[key] = ((pos+step)%count,count,time.monotonic()+30)
            self.wake.set()

    def clear(self, key, spec):
        scope = spec['packageId'],spec['widgetKey']
        for item in list(self.baselines):
            if item[0]==key:
                del self.baselines[item]
        for identity in list(self.pending):
            if identity[:2]==scope:
                del self.pending[identity]
        with self.lock:
            self.positions.pop(key,None)

    def bind(self, key, spec, panel, ready):
        live = panel['live']
        settings = spec['packageSettings']
        src = live['desktop']

        def observe(login, rows, pages, index):
            if ready and live.get('changes'):
                names = {n.strip().casefold() for n in settings[src['selection']].split(',') if n.strip()}
                for event, rule in live['changes'].items():
                    if not settings[rule['enabled']]:
                        continue
                    identity = (spec['packageId'],spec['widgetKey'],login,event)
                    current = {row['name']:row[rule['metric']] for row in rows
                               if not names or row['name'].casefold() in names}
                    previous = self.baselines.get((key,identity),{})
                    self.baselines[key,identity] = current
                    fresh = []
                    for name, value in current.items():
                        if value <= previous.get(name,value):
                            continue
                        stamp = (identity,name,value)
                        if stamp in self.sent:
                            continue
                        if len(self.sent)>=4096:
                            self.sent.pop(next(iter(self.sent)))
                        self.sent[stamp] = True
                        fresh.append(name)
                    if fresh and len(self.pending)<8:
                        template = panel['notifications'][event]
                        source = ', '.join(fresh[:3]) + (f' +{len(fresh)-3}' if len(fresh)>3 else '')
                        message = template['message'].replace('{source}',source)[:200]
                        self.pending[identity] = (time.monotonic(), dict(template,message=message))
            with self.lock:
                if not live.get('swipe') or pages==1:
                    self.positions.pop(key,None)
                    return index%pages
                pos, _, until = self.positions.get(key,(0,pages,0))
                pos = (pos if time.monotonic()<until else index)%pages
                self.positions[key] = (pos,pages,until)
                spec['_swipePages'] = pages
                return pos
        return observe

    def next(self):
        now = time.monotonic()
        while self.pending and now>=self.next_banner:
            stamp, banner = self.pending.pop(next(iter(self.pending)))
            if now-stamp<20:
                self.next_banner = now+5
                return banner

