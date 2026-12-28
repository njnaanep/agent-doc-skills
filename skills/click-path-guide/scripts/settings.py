"""A project's settings file: what is particular to one application, so the skill need not be.

    python settings.py [--config PATH]      check the file and print what it says

The file is optional. It is .claude/doc-skills.json in the current folder or the nearest folder
above that has one, or the file named with --config. reference/settings.md describes every key.
An unknown key is an error: a misspelt safety setting must not pass for a set one.
"""

import argparse
import json
import os
import re
import sys

# Output that goes to a pipe or a file has the system's own encoding, which on Windows cannot hold
# every character a page shows. The scripts that print what a page or a file says import this module.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

PLACE = os.path.join(".claude", "doc-skills.json")
TOP = {"product": str, "areas": list, "allowedWords": list, "guide": dict}
GUIDE = {"baseUrl": str, "signIn": dict, "testCopyProof": dict, "allowRequests": list,
         "refuseRequests": list, "allowSockets": bool, "hide": list, "paper": str}
SIGN_IN = {"path": str, "user": str, "password": str, "submit": str, "done": str, "requests": list}
PROOF = {"path": str, "text": str}


class SettingsError(Exception):
    pass


def find(start="."):
    folder = os.path.abspath(start)
    while True:
        path = os.path.join(folder, PLACE)
        if os.path.isfile(path):
            return path
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent


def _check(value, keys, where, required=()):
    for key, item in value.items():
        if key not in keys:
            raise SettingsError(f"{where}: unknown key {key!r} (known: {', '.join(sorted(keys))})")
        if not isinstance(item, keys[key]):
            raise SettingsError(f"{where}.{key}: expected {keys[key].__name__}, got {type(item).__name__}")
    for key in required:
        if not value.get(key):
            raise SettingsError(f"{where}: {key!r} is missing")


def _strings(value, where):
    for item in value:
        if not isinstance(item, str) or not item:
            raise SettingsError(f"{where}: every entry must be a non-empty string")


def load(path=None):
    """The settings as a dict, {} when there is no file. An explicit path must exist."""
    path = path or find()
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError as e:
        raise SettingsError(f"cannot read {path}: {e.strerror}")
    except ValueError as e:
        raise SettingsError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise SettingsError(f"{path}: expected an object")
    _check(data, TOP, path)
    for key in ("areas", "allowedWords"):
        _strings(data.get(key, []), key)
    guide = data.get("guide", {})
    _check(guide, GUIDE, "guide")
    _strings(guide.get("hide", []), "guide.hide")
    if "signIn" in guide:
        _check(guide["signIn"], SIGN_IN, "guide.signIn", ("path", "user", "password", "submit", "done"))
    if "testCopyProof" in guide:
        _check(guide["testCopyProof"], PROOF, "guide.testCopyProof", ("path", "text"))
    if guide.get("paper", "letter") not in ("letter", "a4"):
        raise SettingsError("guide.paper: expected \"letter\" or \"a4\"")
    for key, entries in (("guide.allowRequests", guide.get("allowRequests", [])),
                         ("guide.refuseRequests", guide.get("refuseRequests", [])),
                         ("guide.signIn.requests", guide.get("signIn", {}).get("requests", []))):
        for entry in entries:
            parse_request(entry, key)
    return data


def parse_request(entry, where="request"):
    """'POST /api/items/*' or {"request": …, "body": "<regular expression>"} as
    (method, address pattern, body pattern or None)."""
    body = None
    if isinstance(entry, dict):
        _check(entry, {"request": str, "body": str}, where, ("request", "body"))
        try:
            body = re.compile(entry["body"], re.S)
        except re.error as e:
            raise SettingsError(f"{where}: {entry['body']!r} is not a regular expression: {e}")
        entry = entry["request"]
    m = re.fullmatch(r"([A-Z]+) ((?:https?://[^/\s*]+)?/\S*)", entry) if isinstance(entry, str) else None
    if not m:
        raise SettingsError(f"{where}: {entry!r} is not \"METHOD /path\" or \"METHOD http://host/path\"")
    return m[1], m[2], body


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", metavar="PATH", help="the settings file (default: the nearest .claude/doc-skills.json)")
    a = p.parse_args()
    try:
        path = a.config or find()
        data = load(path)
    except SettingsError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"ok: {path}" if path else "no settings file; the defaults apply")
    if data:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
