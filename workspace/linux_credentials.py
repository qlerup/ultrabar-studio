"""Encrypt Studio settings using a per-user key held by Secret Service."""
import fcntl
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
import gi
gi.require_version("Secret", "1")
from gi.repository import GLib, Secret

from editor import EditError

SCHEMA = Secret.Schema.new("dk.qlerup.UltraBarStudio", Secret.SchemaFlags.NONE,
                           {"purpose": Secret.SchemaAttributeType.STRING})
ATTRIBUTES = {"purpose": "connection-settings-v1"}
PREFIX = b"ultrabar-keyring-v1:"


def protect(raw, decrypt=False):
    if decrypt and not raw.startswith(PREFIX):
        raise EditError("Reconnect this integration on Linux to save its credentials in your desktop keyring.")
    try:
        # Serialize first-time key creation across Studio processes on the same desktop.
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
        with (runtime / "ultrabar-keyring.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            key = Secret.password_lookup_sync(SCHEMA, ATTRIBUTES, None)
            if key is None:
                if decrypt:
                    raise EditError("The Studio key is missing from this desktop keyring.")
                key = Fernet.generate_key().decode("ascii")
                if not Secret.password_store_sync(SCHEMA, ATTRIBUTES, Secret.COLLECTION_DEFAULT,
                                                  "UltraBar Studio connections", key, None):
                    raise EditError("Could not save the Studio key in the desktop keyring.")
        cipher = Fernet(key.encode("ascii"))
        if decrypt:
            return cipher.decrypt(raw[len(PREFIX):])
        return PREFIX + cipher.encrypt(raw)
    except (GLib.Error, OSError, InvalidToken, ValueError) as exc:
        raise EditError("Could not protect or unlock Studio connections. Check that your desktop keyring is available and unlocked.") from exc
