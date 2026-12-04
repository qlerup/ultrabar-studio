"""Refresh the Store section of the repository landing page."""
import html
import json
from pathlib import Path
from urllib.request import urlopen

CATALOG = "https://raw.githubusercontent.com/qlerup/ultrabar-store/catalog/catalog.json"
README = Path(__file__).resolve().parents[1] / "README.md"
START = "<!-- store-catalog:start -->"
END = "<!-- store-catalog:end -->"


def cell(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a non-empty Store listing field")
    return html.escape(" ".join(value.split()))


def render(catalog):
    if catalog["schemaVersion"] != 1 or not isinstance(catalog["packages"], list):
        raise ValueError("Unsupported Store catalog")
    packages = sorted(catalog["packages"], key=lambda p: (p["name"].casefold(), p["id"]))
    if not packages:
        return "The Store currently has no published packages."
    types = {"corebar-app": "App", "corebar-widget": "Widget"}
    rows = ["<table>", "<tr><th>Name</th><th>Type</th><th>Version</th><th>Description</th></tr>"]
    for package in packages:
        kind = types.get(package["type"], package["type"])
        values = (package["name"], kind, package["version"], package["description"])
        rows.append("<tr>" + "".join(f"<td>{cell(value)}</td>" for value in values) + "</tr>")
    return "\n".join([*rows, "</table>"])


def main():
    original = README.read_text(encoding="utf-8")
    if original.count(START) != 1 or original.count(END) != 1 or original.index(END) < original.index(START):
        raise ValueError("Expected one marked Store section in the README")
    with urlopen(CATALOG, timeout=30) as response:
        table = render(json.load(response))
    before = original.split(START)[0]
    after = original.split(END)[1]
    updated = f"{before}{START}\n\n{table}\n\n{END}{after}"
    if original != updated:
        README.write_text(updated, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
