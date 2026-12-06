"""Drive identifiers used in Studio widget profiles."""
import re


def valid_drive(value):
    if not isinstance(value, str):
        return False
    if re.fullmatch(r"[A-Z]:\\", value) or value == "/":
        return True
    return (value.startswith("/") and len(value) <= 4096 and value.isprintable()
            and all(part not in ("", ".", "..") for part in value[1:].split("/")))
