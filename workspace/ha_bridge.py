"""Studio-owned Home Assistant connection and selected-entity API."""
import base64
import json
import re
import threading
import time
import uuid
from urllib.parse import urlsplit

import http.client
from flask import jsonify, request

from bambu import protect
from editor import EditError, atomic_json

ENTITY = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
FIELDS = ("entity_id", "domain", "name", "state", "unit_of_measurement", "actions", "attributes")


class HomeAssistant:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.profile = None
        self.rows = {}
        self.stamp = 0

    def profile_info(self):
        with self.lock:
            if self.profile is None and self.path.exists():
                raw = base64.b64decode(json.loads(self.path.read_text())["protected"])
                self.profile = json.loads(protect(raw, True))
            return self.profile or {}

    def fetch(self, profile, entity=None, command=None):
        url = profile["url"] + "/api/ultrabar/v1/entities"
        if entity:
            if not ENTITY.fullmatch(entity):
                raise EditError("Invalid Home Assistant entity.")
            url += "/" + entity
        parts = urlsplit(url)
        client = (http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection)(
            parts.hostname, parts.port, timeout=3)
        try:
            client.request("POST" if command else "GET", parts.path,
                           json.dumps(command) if command else None,
                           {"Authorization":"Bearer "+profile["token"], "Content-Type":"application/json"})
            response = client.getresponse()
            if response.status != 200:
                raise EditError(f"Home Assistant returned HTTP {response.status}.")
            raw = response.read(4_000_001)
            if len(raw) > 4_000_000:
                raise EditError("Home Assistant catalog is too large.")
            return json.loads(raw)
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise EditError("Could not read the UltraBar API. Check the address, token and integration.") from exc
        finally:
            client.close()

    def catalog(self, refresh=False):
        with self.lock:
            profile = self.profile_info()
            if not profile:
                return {}
            if refresh or time.monotonic() - self.stamp >= 2:
                self.rows = self.read_catalog(profile)
                self.stamp = time.monotonic()
            return self.rows.copy()

    def read_catalog(self, profile):
        data = self.fetch(profile)
        if not isinstance(data, dict) or not isinstance(data.get("entities"), list):
            raise EditError("Expected an UltraBar entity catalog.")
        return {r["entity_id"]: {k:r.get(k) for k in FIELDS} for r in data["entities"]
                if isinstance(r, dict) and ENTITY.fullmatch(str(r.get("entity_id","")))}

    def connect(self, url, token):
        if not isinstance(url, str) or not isinstance(token, str) or not token.strip():
            raise EditError("Enter a Home Assistant URL and access token.")
        parsed = urlsplit(url.strip())
        if parsed.scheme not in ("http","https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise EditError("Enter a valid Home Assistant HTTP or HTTPS address.")
        with self.lock:
            url = url.strip().rstrip("/")
            old = self.profile_info()
            profile = dict(url=url, token=token.strip(), id=old.get("id") if url==old.get("url") else uuid.uuid4().hex)
            rows = self.read_catalog(profile)
            encrypted = base64.b64encode(protect(json.dumps(profile).encode())).decode()
            atomic_json(self.path, {"protected":encrypted})
            self.profile, self.rows, self.stamp = profile, rows, time.monotonic()

    def command(self, spec, event):
        with self.lock:
            profile = self.profile_info()
            entity = spec.get("entityId")
            if not profile or spec.get("haConnection") != profile["id"] or event.get("entity") != entity:
                return
            row = self.catalog().get(entity)
            command = event.get("command")
            if not row or not isinstance(command,dict) or command.get("action") not in (row["actions"] or []):
                return
            self.fetch(profile, entity, command)
            self.stamp = 0

    def attach(self, widgets):
        selected = [s for s in widgets.values() if s.get("kind") == "homeassistant"]
        if not selected:
            return
        try:
            with self.lock:
                rows, connection = self.catalog(), self.profile_info().get("id")
        except EditError:
            rows, connection = {}, None
        for spec in selected:
            spec["haState"] = rows.get(spec.get("entityId")) if connection and connection == spec.get("haConnection") else None


def register(server):
    bridge = server.ha_bridge = HomeAssistant(server.DATA_DIR / "home-assistant.json")

    @server.app.route("/api/home-assistant/catalog", methods=["GET","POST"])
    def ha_catalog():
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            bridge.connect(data.get("url"), data.get("token"))
        with bridge.lock:
            profile = bridge.profile_info()
            return jsonify(url=profile.get("url",""), connection=profile.get("id",""),
                           entities=list(bridge.catalog(refresh=True).values()))
