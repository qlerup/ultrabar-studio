"""GTK desktop entry point for UltraBar Studio on Ubuntu."""
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from urllib.parse import urlsplit

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gio, GLib, Gtk, WebKit2
from waitress import create_server

import discovery
import server


def local_networks():
    def ip(*args):
        return json.loads(subprocess.check_output(["ip", "-j", "-4", *args], timeout=5))

    interfaces = {route.get("dev") for route in ip("route", "show", "default")}
    networks = []
    for adapter in ip("address", "show", "up"):
        if adapter["ifname"] not in interfaces:
            continue
        for info in adapter["addr_info"]:
            addr = ipaddress.IPv4Address(info["local"])
            if addr.is_private and not addr.is_loopback and not addr.is_link_local:
                network = ipaddress.IPv4Network((addr, max(24, info["prefixlen"])), strict=False)
                networks.append((str(addr), network))
    return networks[:4]


def install_package(path):
    # Polkit asks for authorization in the desktop session.
    result = subprocess.run(["/usr/bin/pkexec", "/usr/bin/apt-get", "install", "-y", str(path)])
    if result.returncode:
        raise server.updates.UpdateError("Installation was cancelled or failed. You can retry or install the verified .deb manually.")


class Studio(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="dk.qlerup.UltraBarStudio")
        self.http = None
        self.window = None
        self.chooser_lock = threading.Lock()

    def do_activate(self):
        if self.window:
            self.window.present()
            return
        server.DATA_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        discovery.local_networks = local_networks
        server.updates.remove_old_installers(server.DATA_DIR / "updates")
        def update(path):
            install_package(path)
            GLib.timeout_add(800, self.quit)
        server.update_launcher = update
        server.package_folder_picker = self.choose_folder
        server.audio_folder_picker = lambda: self.choose_folder("Choose an MP3 or WAV folder")
        self.http = create_server(server.app, host="127.0.0.1", port=0, threads=4)
        self.host = f"127.0.0.1:{self.http.effective_port}"
        server.app.config["ALLOWED_HOSTS"] = {self.host}
        server.pc_standby.start()
        server.activity_monitor.start()
        threading.Thread(target=self.http.run, daemon=True).start()
        self.window = Gtk.ApplicationWindow(application=self, title="UltraBar Studio")
        self.window.set_default_size(1200, 800)
        self.window.set_icon_name("ultrabar-studio")
        self.view = WebKit2.WebView()
        self.view.connect("decide-policy", self.navigation)
        self.view.get_context().connect("download-started", self.download)
        self.window.add(self.view)
        self.window.show_all()
        self.view.load_uri(f"http://{self.host}/")

    def navigation(self, view, decision, kind):
        if kind in (WebKit2.PolicyDecisionType.NAVIGATION_ACTION, WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION):
            uri = urlsplit(decision.get_navigation_action().get_request().get_uri())
            if uri.scheme != "http" or uri.netloc != self.host:
                decision.ignore()
                return True
        return False

    def choose_folder(self, title="Choose package folder"):
        if not self.chooser_lock.acquire(blocking=False):
            raise OSError("A chooser is already open.")
        done = threading.Event()
        result = []

        def show():
            try:
                dlg = Gtk.FileChooserDialog(title=title, transient_for=self.window,
                                            action=Gtk.FileChooserAction.SELECT_FOLDER)
                dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Choose", Gtk.ResponseType.OK)
                if dlg.run() == Gtk.ResponseType.OK:
                    result.append(dlg.get_filename())
                dlg.destroy()
            finally:
                done.set()
            return False

        try:
            GLib.idle_add(show)
            done.wait()
            return result
        finally:
            self.chooser_lock.release()

    def download(self, context, download):
        def destination(item, name):
            dlg = Gtk.FileChooserDialog(title="Save file", transient_for=self.window,
                                        action=Gtk.FileChooserAction.SAVE)
            dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
            dlg.set_current_name(Path(name).name)
            dlg.set_do_overwrite_confirmation(True)
            if dlg.run() == Gtk.ResponseType.OK:
                item.set_allow_overwrite(True)
                item.set_destination(Path(dlg.get_filename()).as_uri())
            else:
                item.cancel()
            dlg.destroy()
            return True

        download.connect("decide-destination", destination)

    def do_shutdown(self):
        if self.http:
            server.pc_standby.close()
            server.activity_monitor.stop.set()
            server.native_widgets.stop.set()
            server.bambu.close()
            server.companion.stop.set()
            self.http.close()
            self.http.task_dispatcher.shutdown()
        Gtk.Application.do_shutdown(self)


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(Studio().run(sys.argv))

