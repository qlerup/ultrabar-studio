"""Package-defined OAuth device grants and read-only paged GraphQL collections."""
import base64
import hashlib
import http.client
import ipaddress
import json
import socket
import threading
import time
import webbrowser
from urllib.parse import urlencode, urlsplit

from bambu import protect
from editor import atomic_json, EditError
from desktop_contract import validate


def fetch(url, form=None, token=None, body=None):
    target = urlsplit(url)
    headers = {'Accept':'application/json','User-Agent':'UltraBarStudio'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if form:
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
        data = urlencode(form).encode()
    else:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(body).encode()
    # Resolve once, pin a public address and still verify TLS against the original host.
    addresses = socket.getaddrinfo(target.hostname, 443, type=socket.SOCK_STREAM)
    ips = [a[4][0] for a in addresses if ipaddress.ip_address(a[4][0]).is_global]
    conn = http.client.HTTPSConnection(target.hostname, timeout=12)
    conn._create_connection = lambda addr, *args, **kw: socket.create_connection((ips[0],443), *args, **kw)
    try:
        conn.request('POST', target.path, data, headers)
        res = conn.getresponse()
        if res.status == 401:
            raise EditError('Authorization expired. Sign in again.')
        if res.status != 200 and not (form and res.status == 400):
            raise EditError('Service returned HTTP %d. Check access and retry.' % res.status)
        raw = res.read(1048577)
        if len(raw)>1048576:
            raise EditError('Service response too large.')
        return json.loads(raw)
    finally:
        conn.close()


def field(data, path):
    for part in path.split('.'):
        if part=='0' and isinstance(data,list):
            if not data:
                return 0
            data=data[0]
        else:
            data = data[part]
    return data


def collection(src, token):
    cursor, rows, account = None, {}, None
    for _ in range(40):
        result = fetch(src['queryUrl'], token=token,
                       body=dict(query=src['query'], variables=dict(after=cursor)))
        if result.get('errors'):
            raise EditError('Query failed. Check access and permissions, then refresh.')
        data = result['data']
        login = field(data, src['account'])
        if not isinstance(login,str) or not login.isprintable() or not 1<=len(login)<=100 or account not in (None,login):
            raise ValueError()
        account = login
        group = field(data, src['collection'])
        for item in group['nodes']:
            name = field(item, src['name'])
            if not isinstance(name,str) or ',' in name or not name.isprintable() or not 1<=len(name)<=180:
                raise ValueError()
            values = {k:field(item,path) for k,path in src['metrics'].items()}
            if any(type(n) is not int or n<0 or n>2**53 for n in values.values()):
                raise ValueError()
            rows[name] = dict(values,name=name,total=sum(values[k] for k in src['sum']))
        if len(rows)>2000:
            break
        if not group['pageInfo']['hasNextPage']:
            return account, list(rows.values())
        cursor = group['pageInfo']['endCursor']
        if not isinstance(cursor,str) or not cursor:
            raise ValueError()
    raise EditError('Too many results. Limit service access and refresh.')


def page(src, settings, login, rows, index):
    names = {s.strip().casefold() for s in settings.get(src['selection'],'').split(',') if s.strip()}
    selected = [r for r in rows if not names or r['name'].casefold() in names]
    if settings.get(src['active']):
        selected = [r for r in selected if r['total']]
    sort = settings.get(src['sort'],'total')
    selected.sort(key=lambda r:(-r[sort] if sort in src['metrics'] or sort=='total' else 0,r['name'].casefold()))
    size = src['pageSize']
    count = len(selected)
    pages = max(1,(count+size-1)//size)
    pos = index % pages
    totals = {k:sum(r[k] for r in selected) for k in [*src['metrics'],'total']}
    return dict(totals,ready=True,login=login,count=count,page=f'{pos+1} / {pages}',
                rows=selected[pos*size:(pos+1)*size])


def credential(reply, previous=None):
    if not reply.get('access_token'):
        raise EditError('Authorization failed or expired. Sign in again.')
    return dict(access=reply['access_token'], refresh=reply.get('refresh_token',previous),
                expires=time.time()+int(reply.get('expires_in') or 10**9))


class Session:
    def __init__(self, path, live):
        self.path, self.live = path, live
        self.src = live['desktop']
        self.lock = threading.RLock()
        self.pending = None
        self.generation = 0
        self.busy = False
        self.reset()

    def reset(self):
        self.generation += 1
        self.pending = None
        self.busy = False
        self.rows = []
        self.login = self.error = ''
        self.due = 0

    def save(self, auth):
        encrypted = protect(json.dumps(auth).encode())
        atomic_json(self.path,dict(protected=base64.b64encode(encrypted).decode()))

    def authorize(self, action):
        src = self.src
        with self.lock:
            if action=='disconnect':
                self.path.unlink(missing_ok=True)
                self.reset()
            elif action=='cancel':
                self.pending = None
            elif action=='refresh':
                self.due = 0
            elif action=='manage':
                webbrowser.open(src['manageUrl'])
            elif action=='open' and self.pending:
                webbrowser.open(src['verifyUrl'])
            elif action=='connect':
                grant = fetch(src['deviceUrl'],form=dict(client_id=src['clientId']))
                if grant.get('verification_uri')!=src['verifyUrl'] or not grant.get('device_code'):
                    raise EditError('The provider did not return the configured sign-in URL.')
                code = grant['user_code']
                if not isinstance(code,str) or not 1<=len(code)<=32 or not code.isprintable():
                    raise ValueError()
                period = max(5,int(grant.get('interval',5)))
                self.pending = dict(code=code,private=grant['device_code'],interval=period,
                                    next=time.time()+period,until=time.time()+min(1800,int(grant['expires_in'])))
                self.error = ''
                webbrowser.open(src['verifyUrl'])
            elif action not in ('status','poll'):
                raise EditError('Unknown connection action.')
            if self.pending:
                p = self.pending
                if time.time()>=p['until']:
                    self.pending = None
                    self.error = 'Code expired. Sign in again.'
                elif action=='poll' and time.time()>=p['next']:
                    p['next'] = time.time()+p['interval']
                    data = fetch(src['tokenUrl'],form=dict(client_id=src['clientId'],device_code=p['private'],
                                 grant_type='urn:ietf:params:oauth:grant-type:device_code'))
                    if data.get('error')=='slow_down':
                        p['interval'] = max(p['interval']+5,int(data.get('interval',0)))
                        p['next'] = time.time()+p['interval']
                    elif data.get('error')!='authorization_pending':
                        self.pending = None
                        self.save(credential(data))
                        self.reset()
            self.schedule()
            return dict(saved=self.path.exists(),login=self.login,error=self.error,busy=self.busy,
                        code=self.pending['code'] if self.pending else '',items=sorted(
                            (r['name'] for r in self.rows),key=str.casefold))

    def schedule(self):
        if self.path.exists() and not self.busy and time.time()>=self.due:
            self.busy = True
            threading.Thread(target=self.refresh,args=(self.generation,),daemon=True).start()

    def refresh(self, generation):
        try:
            auth = json.loads(protect(base64.b64decode(json.loads(self.path.read_text())['protected']),True))
            if auth['expires']<time.time()+120:
                if not auth['refresh']:
                    raise EditError('Session expired. Sign in again.')
                auth = credential(fetch(self.src['tokenUrl'],form=dict(client_id=self.src['clientId'],
                                  grant_type='refresh_token',refresh_token=auth['refresh'])),auth['refresh'])
                with self.lock:
                    if generation!=self.generation:
                        return
                    self.save(auth)
            login, rows = collection(self.src,auth['access'])
            error = ''
        except Exception as exc:
            login, rows = '', []
            error = str(exc) if isinstance(exc,EditError) else 'Could not load data. Check network and saved login.'
        with self.lock:
            if generation==self.generation:
                self.login, self.rows, self.error = login, rows, error
                self.due = time.time()+self.live['interval']
                self.busy = False

    def sample(self, settings, interaction=None):
        if not self.lock.acquire(blocking=False):
            return dict(status='loading')
        try:
            if not self.path.exists():
                return dict(status='setup')
            self.schedule()
            if not self.login:
                return dict(status='loading' if self.busy else 'error')
            index = int(time.time()//self.live.get('pageSeconds',10))
            result=page(self.src,settings,self.login,self.rows,index)
            if interaction:
                pages=max(1,(result['count']+self.src['pageSize']-1)//self.src['pageSize'])
                chosen=interaction(self.login,self.rows,pages,index)
                if chosen!=index%pages:
                    result=page(self.src,settings,self.login,self.rows,chosen)
            return dict(status='ready',data=result)
        finally:
            self.lock.release()


class Desktop:
    def __init__(self, server):
        self.server = server
        self.sessions = {}
        self.lock = threading.Lock()

    def session(self, record, live, key):
        template = next(w for w in record['widgets'] if w['id']==key)
        validate(live['desktop'],template['studio']['settings']['fields'])
        scope = [record['id'],record.get('publisher'),key,live['desktop']]
        digest = hashlib.sha256(json.dumps(scope,sort_keys=True).encode()).hexdigest()
        with self.lock:
            if digest not in self.sessions:
                path = self.server.DATA_DIR/'desktop-connections'/(digest+'.json')
                self.sessions[digest] = Session(path,live)
            return self.sessions[digest]

