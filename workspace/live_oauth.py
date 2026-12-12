"""Device authorization. Packages select an adapter, never a URL."""
import base64
import http.client
import json
import threading
import time
import webbrowser
from urllib.parse import urlencode

from bambu import protect
from editor import EditError, atomic_json


def github(path, token=None, **form):
    conn = http.client.HTTPSConnection('github.com' if form else 'api.github.com', timeout=10)
    headers = {'Accept':'application/json', 'User-Agent':'UltraBar-Studio'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if form:
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    try:
        conn.request('POST' if form else 'GET', path, urlencode(form) if form else None, headers)
        res = conn.getresponse()
        if res.status == 404 and path.startswith('/apps/'):
            raise EditError('The publisher has not registered this GitHub App yet. You can still use a token.')
        if res.status == 401:
            raise EditError('GitHub access expired. Sign in again.')
        if res.status != 200:
            raise EditError('GitHub returned HTTP %d. Try again later.' % res.status)
        return json.loads(res.read(4000000))
    except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
        raise EditError('Could not reach GitHub. Try again.') from exc
    finally:
        conn.close()


def items(path, field, token):
    for page in range(1, 21):
        rows = github(f'{path}?per_page=100&page={page}', token)[field]
        yield from rows
        if len(rows) < 100:
            return
    raise EditError('Too many results. Limit the installation to selected repositories.')


def discover(config, publisher):
    app = github('/apps/' + config['app'])
    if (app['owner']['login'].lower() != publisher.lower() or app['slug'] != config['app']
            or any(v != 'read' for v in app['permissions'].values())):
        raise EditError('The app owner or read-only permissions could not be verified.')
    return app['client_id']


def credentials(response, client):
    token = response.get('access_token', '')
    if not token or len(token.encode()) > 190 or not token.isprintable():
        raise EditError('Sign in again or check GitHub Device Flow settings.')
    return dict(client=client, token=token, refresh=response.get('refresh_token'),
                expires=time.time()+response['expires_in'] if response.get('expires_in') else 0)


def save(path, data):
    raw = json.dumps(data).encode()
    atomic_json(path, dict(oauth=base64.b64encode(protect(raw)).decode()))


def read(path, config):
    if not path.exists():
        return {}
    stored = json.loads(path.read_bytes())
    if 'oauth' not in stored:
        return dict(manual=True)
    data = json.loads(protect(base64.b64decode(stored['oauth']), True))
    if not config or data['app'] != config['app']:
        raise EditError('Authorization changed. Disconnect and sign in again.')
    if data['expires'] and time.time()+300 >= data['expires']:
        if not data['refresh']:
            raise EditError('Sign in again to renew your session.')
        fresh = github('/login/oauth/access_token', client_id=data['client'],
                       grant_type='refresh_token', refresh_token=data['refresh'])
        data.update(credentials(fresh, data['client']))
        save(path, data)
    return data


def catalog(data, config):
    token = data['token']
    account = github('/user', token)
    data.update(login=account['login'], repositories=[], installation=0)
    if 'repositoryField' not in config:
        return
    installation = next((x for x in items('/user/installations', 'installations', token)
                         if x['account']['id'] == account['id'] and x['app_slug'] == config['app']
                         and not x.get('suspended_at')), None)
    if installation:
        number = int(installation['id'])
        names = [repo['name'] for repo in items(f'/user/installations/{number}/repositories','repositories',token)
                 if not repo['archived'] and repo['owner']['id'] == account['id']]
        data.update(installation=number, repositories=sorted(names, key=str.lower))


class DeviceFlow:
    def __init__(self):
        self.lock = threading.RLock()
        self.pending = {}

    def secret(self, path, config):
        with self.lock:
            data = read(path, config)
            if data.get('manual'):
                raw = json.loads(path.read_bytes())['protected']
                return protect(base64.b64decode(raw), True), {}
            if not data.get('token'):
                raise EditError('Connect first.')
            return data['token'].encode(), dict(provider=config['provider'], installation=data['installation'])

    def action(self, path, config, publisher, operation, changed):
        with self.lock:
            now = time.monotonic()
            session = self.pending.get(path)
            if session and (session['expires'] <= now or session['app'] != config['app']):
                self.pending.pop(path)
                session = None
                if operation == 'poll':
                    raise EditError('The code expired. Start sign-in again.')
            if operation == 'cancel':
                self.pending.pop(path, None)
                session = None
            if operation == 'start':
                client = discover(config, publisher)
                response = github('/login/device/code', client_id=client)
                if 'device_code' not in response:
                    raise EditError('GitHub Device Flow is unavailable. Check the app registration.')
                wait = max(5, response.get('interval',5))
                session = self.pending[path] = dict(client=client, app=config['app'],
                    device=response['device_code'], code=response['user_code'],
                    interval=wait, expires=now+response['expires_in'], due=now+wait)
                webbrowser.open('https://github.com/login/device')
            if operation == 'poll' and session and now >= session['due']:
                session['due'] = now + session['interval']
                result = github('/login/oauth/access_token', client_id=session['client'],
                    device_code=session['device'], grant_type='urn:ietf:params:oauth:grant-type:device_code')
                error = result.get('error')
                if error == 'slow_down':
                    session['interval'] += 5
                    session['due'] = time.monotonic()+session['interval']
                elif error != 'authorization_pending':
                    self.pending.pop(path)
                    if error:
                        raise EditError('GitHub authorization was declined or expired. Sign in again.')
                    data = credentials(result, session['client'])
                    data['app'] = config['app']
                    catalog(data, config)
                    save(path, data)
                    changed()
                    session = None
            if operation == 'install':
                discover(config, publisher)
                webbrowser.open('https://github.com/apps/'+config['app']+'/installations/new')
            data = read(path, config) if not session else {}
            if operation == 'refresh' and data.get('token'):
                catalog(data, config)
                save(path, data)
                changed()
            if session:
                return dict(code=session['code'], wait=max(1,int(session['due']-time.monotonic()+1)))
            return {k:data[k] for k in ('login','repositories','installation','manual') if k in data}
