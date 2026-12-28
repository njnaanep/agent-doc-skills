"""Open a web application in a headless browser, sign in, and take marked screenshots, with every
request that could write refused.

    python capture.py --check [--base URL] [--config PATH] [--user NAME --password-env NAME]

--check opens the application, proves it is the test copy when the settings ask for that, signs
in when a user is given, reports, and exits. A capture script calls add_args() and connect().
"""

import argparse
import base64
import json
import os
import sys
import time

import cdp
import guard_out
import rules
import settings
import tunnel

# Sockets carry writes that request interception does not see. This sends them, and nothing else,
# to a proxy that is not there. It holds in workers too, which a script in the page would not.
NO_SOCKETS = "http={0};https={0};socks=127.0.0.1:9"
# Peer connections send datagrams past any proxy unless told not to. Through a relay over TCP they
# still get out: nothing sets that apart from other traffic. Older browsers know the
# second name only.
NO_DATAGRAMS = ("--webrtc-ip-handling-policy=disable_non_proxied_udp", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp")
# Without these the browser sends requests of its own, which would be refused and reported.
QUIET = ("--disable-background-networking", "--disable-component-update", "--disable-sync")


PROOF_SECONDS = 15


class CaptureError(Exception):
    pass


# What the capture scripts call. Anything here is reported in one line; the rest is a bug.
ERRORS = (CaptureError, settings.SettingsError, guard_out.GuardError, cdp.BrowserError, cdp.CDPError)


# Numbered markers drawn into the live page before a shot. __mark(n, el, where, dx, dy) places
# badge n beside el (a selector or an element); where is left, right, tl, tr, b or in.
PAGE_JS = """
window.__mark = (n, el, where = 'left', dx = 0, dy = 0) => {
  if (typeof el === 'string') el = document.querySelector(el);
  if (!el) return false;
  const r = el.getBoundingClientRect();
  const d = document.createElement('div');
  d.className = '__mk'; d.textContent = n;
  Object.assign(d.style, { position: 'fixed', zIndex: 2147483647, width: '22px', height: '22px', borderRadius: '50%',
    background: '#d9480f', color: '#fff', font: '700 12.5px/22px Segoe UI, Arial, sans-serif', textAlign: 'center',
    boxShadow: '0 0 0 2px #fff, 0 1px 3px rgba(0,0,0,.35)', pointerEvents: 'none' });
  const middle = r.top + r.height / 2 - 11;
  const [x, y] = { left: [r.left - 26, middle], right: [r.right + 4, middle], tl: [r.left - 8, r.top - 8],
    tr: [r.right - 14, r.top - 8], b: [r.left + r.width / 2 - 11, r.bottom + 3], in: [r.left + 4, middle] }[where];
  d.style.left = (x + dx) + 'px'; d.style.top = (y + dy) + 'px';
  // An open modal dialog covers everything outside itself, whatever the z-index.
  (el.closest('dialog[open]') || document.body).appendChild(d); return true;
};
window.__unmark = () => document.querySelectorAll('.__mk').forEach(e => e.remove());
window.__find = (sel, text) => {
  const all = [...document.querySelectorAll(sel)];
  if (text === null || text === undefined) return all[0];
  const words = e => e.textContent.trim();
  return all.find(e => words(e) === text) || all.find(e => words(e).includes(text));
};
"""


def body_of(sent):
    """The body of an intercepted request: "" when it has none, None when it cannot be read whole.
    The browser leaves out what it does not hold itself, such as a file, and its own text version
    leaves out what is not text."""
    parts = sent.get("postDataEntries") or ()
    if not parts:
        return None if sent.get("hasPostData") else ""
    if any("bytes" not in p for p in parts):
        return None
    try:
        return b"".join(base64.b64decode(p["bytes"]) for p in parts).decode("utf-8")
    except UnicodeDecodeError:
        return None


class Browser:
    """The application in a headless browser: 1440x900 at device scale 2, light scheme. Shots are
    written as <out>/<name>.png. A target is a CSS selector, narrowed by the visible text of the
    element when `text` is given."""

    def __init__(self, base, guard, out=None, browser=None, hide=(), sockets=False, scheme="light"):
        self.base = base.rstrip("/")
        self.rules = guard
        self.out = out
        self.hide = list(hide)
        self.refused = []
        self._away = None
        self._tunnel = tunnel.Tunnel()
        through = f"socks5://{tunnel.HOST}:{self._tunnel.port}"
        proxy = through if sockets else NO_SOCKETS.format(through)
        try:
            self._process = cdp.launch(browser, args=(
                *QUIET, *NO_DATAGRAMS, f"--proxy-server={proxy}", "--proxy-bypass-list=<-loopback>"))
        except BaseException:
            self._tunnel.close()
            raise
        try:
            self.page = self._process.page
            client = self._process.client
            client.ended = self._tunnel.close
            client.on("Page.javascriptDialogOpening", self._dialog)
            client.on("Fetch.requestPaused", self._paused)
            # On the browser, not on the page: a page's own interception misses popups, frames of
            # another site, shared workers and service workers.
            client.send("Fetch.enable")
            self.page.send("Page.enable")
            self.page.send("Emulation.setEmulatedMedia",
                           {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
            self.size(1440, 900)
        except BaseException:
            self.close()
            raise

    def _dialog(self, event, session):
        # An open dialog blocks the page and every later call. Leave a page when it asks whether
        # to; answer no to any other question.
        try:
            self._process.client.send("Page.handleJavaScriptDialog",
                                      {"accept": event.get("type") == "beforeunload"}, session=session)
        except cdp.CDPError:
            pass

    def _paused(self, event, session):
        sent = event["request"]
        # The id of a page's outermost frame is the id of the page.
        page = event.get("resourceType") == "Document" and event.get("frameId") == self._process.target
        request = rules.Request(sent["method"], sent["url"], body_of(sent), sent.get("headers", {}), page)
        line = f"{request.method} {request.url.split('?')[0].split('#')[0]}"
        try:
            allowed = self.rules.allows(request)
        except Exception as e:
            # Not the query and not the exception's text: either may hold what the page sent.
            print(f"refused {line}: deciding it failed with {type(e).__name__}", file=sys.stderr)
            allowed = False
        if not allowed:
            if page and not rules.is_local(request.url):
                self._away = line
            if line not in self.refused:
                self.refused.append(line)
        answer = ("Fetch.continueRequest", {}) if allowed else ("Fetch.failRequest", {"errorReason": "BlockedByClient"})
        try:
            self._process.client.send(answer[0], {"requestId": event["requestId"], **answer[1]}, session=session)
        except (cdp.CDPError, OSError):
            pass  # the page moved on and cancelled the request, or the browser closed

    sleep = staticmethod(time.sleep)

    def ev(self, expression):
        """Run JavaScript in the page and return its value; a promise is awaited."""
        r = self.page.send("Runtime.evaluate", {
            "expression": expression, "returnByValue": True, "awaitPromise": True, "userGesture": True})
        if r.get("exceptionDetails"):
            d = r["exceptionDetails"]
            raise CaptureError((d.get("exception") or {}).get("description") or d.get("text"))
        return r["result"].get("value")

    def go(self, path, timeout=60):
        """Load an address of the application. It may keep drawing afterwards: wait() for what you
        will shoot."""
        if not path.startswith("/"):
            raise CaptureError(f"go({path!r}): expected a path that starts with a slash")
        self._away = None
        loaded = self.page.once("Page.loadEventFired")
        r = self.page.send("Page.navigate", {"url": self.base + path})
        if r.get("errorText") and self._away:
            raise CaptureError(f"refusing: {self.base}{path} leads to another machine: {self._away}. Capture from a copy "
                               "that stays on this one, or pass --allow-remote on this run")
        if r.get("errorText"):
            raise CaptureError(f"cannot open {self.base}{path}: {r['errorText']}")
        if r.get("loaderId"):  # absent when only the part after # changed, which loads nothing
            loaded.wait(timeout)

    def _target(self, selector, text):
        # The helpers are gone after a navigation, so every use brings them.
        return f"(() => {{ if (!window.__find) {{ {PAGE_JS} }} return __find({json.dumps(selector)}, {json.dumps(text)}); }})()"

    def _on(self, selector, text, action):
        found = self.ev(f"(() => {{ const e = {self._target(selector, text)}; if (!e) return false; {action}; return true; }})()")
        if not found:
            raise CaptureError(f"nothing on the page matches {selector!r}" + (f" with the text {text!r}" if text else ""))

    def wait(self, selector, text=None, timeout=60):
        """Until the target is there and takes up room on the page."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.ev(f"(() => {{ const e = {self._target(selector, text)}; return !!e && e.getClientRects().length > 0; }})()"):
                return
            time.sleep(0.2)
        refused = f"; refused so far: {', '.join(self.refused)}" if self.refused else ""
        raise CaptureError(f"timed out after {timeout}s waiting for {selector!r}"
                           + (f" with the text {text!r}" if text else "") + refused)

    def click(self, selector, text=None):
        self._on(selector, text, "e.click()")

    def type(self, selector, value, text=None):
        """Replace what is in a field, as typing would."""
        self._on(selector, text, "e.focus(); if (e.select) e.select()")
        self.page.send("Input.insertText", {"text": value})

    def press(self, key):
        """A key by its DOM name: Escape, Enter, Tab, ArrowDown."""
        code = {"Escape": 27, "Enter": 13, "Tab": 9, "ArrowUp": 38, "ArrowDown": 40, "ArrowLeft": 37, "ArrowRight": 39}.get(key)
        if code is None:
            raise CaptureError(f"press({key!r}): not a known key")
        for kind in ("rawKeyDown", "char", "keyUp") if key == "Enter" else ("rawKeyDown", "keyUp"):
            self.page.send("Input.dispatchKeyEvent", {"type": kind, "key": key, "code": key, "windowsVirtualKeyCode": code,
                                                      **({"text": "\r"} if kind == "char" else {})})

    def _hide(self):
        """Take what the settings hide off the page. Whatever measures the page calls this first: an
        element that goes afterwards moves the rest away from its markers."""
        if self.hide:
            css = ", ".join(self.hide) + " { display: none !important; }"
            self.ev("(() => { const s = document.getElementById('__hide') || document.head.appendChild("
                    f"Object.assign(document.createElement('style'), {{id: '__hide'}})); s.textContent = {json.dumps(css)}; }})()")

    def mark(self, number, selector, text=None, where="left", dx=0, dy=0):
        """Draw a numbered marker at a target. A missing target is an error: a step would lose its marker."""
        self._hide()
        self._on(selector, text, f"__mark({json.dumps(number)}, e, {json.dumps(where)}, {dx}, {dy})")

    def unmark(self):
        self.ev("document.querySelectorAll('.__mk').forEach(e => e.remove())")

    def size(self, width, height=900):
        self.width = width
        self.page.send("Emulation.setDeviceMetricsOverride",
                       {"width": width, "height": height, "deviceScaleFactor": 2, "mobile": False})

    def rect(self, selector, text=None):
        """The target's box in CSS pixels, as {x, y, w, h}, or None."""
        self._hide()
        return self.ev(f"(() => {{ const e = {self._target(selector, text)}; if (!e) return null;"
                       " const r = e.getBoundingClientRect(); return {x: r.x, y: r.y, w: r.width, h: r.height}; })()")

    def full_height(self):
        """Grow the page to its tallest scrolling part, up to 5000 pixels, so one shot covers it.
        size() goes back."""
        self._hide()
        h = self.ev("(() => { let m = document.documentElement.scrollHeight; for (const e of document.querySelectorAll('*')) {"
                    " if (e.scrollHeight > e.clientHeight + 4 && ['auto','scroll'].includes(getComputedStyle(e).overflowY))"
                    " m = Math.max(m, e.getBoundingClientRect().top + e.scrollHeight); } return Math.ceil(m + 4); })()")
        self.size(self.width, max(900, min(h, 5000)))
        time.sleep(0.9)
        return h

    def _shoot(self, name, params):
        if not self.out:
            raise CaptureError("no output folder: pass out= to connect()")
        self._hide()
        data = self.page.send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False, **params})["data"]
        os.makedirs(self.out, exist_ok=True)
        path = os.path.join(self.out, f"{name}.png")
        with open(path, "wb") as f:
            f.write(base64.b64decode(data))
        return path

    def clip(self, name, x, y, w, h):
        """Shoot a rectangle of the viewport, in CSS pixels; the PNG comes out at twice that size."""
        return self._shoot(name, {"clip": {"x": x, "y": y, "width": w, "height": h, "scale": 1}})

    def shot(self, name):
        """The whole viewport."""
        return self._shoot(name, {})

    def close(self):
        # First the way out, then the browser: it lets go of what it holds back while it closes.
        self._tunnel.close()
        self._process.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        if self.refused:
            print("refused: " + ", ".join(self.refused), file=sys.stderr)


def add_args(parser):
    parser.add_argument("--base", metavar="URL", help="address of the application (default: guide.baseUrl in the settings)")
    parser.add_argument("--config", metavar="PATH", help="the settings file (default: the nearest .claude/doc-skills.json)")
    parser.add_argument("--user", help="the user to sign in as; without it nobody signs in")
    parser.add_argument("--password-env", metavar="NAME", help="environment variable that holds the password")
    parser.add_argument("--allow-remote", action="store_true",
                        help="capture from an address that is not this machine, for this run only")
    cdp.add_browser_arg(parser)


def _password(a):
    if not a.password_env:
        raise CaptureError("--user needs --password-env NAME, an environment variable that holds the password")
    password = os.environ.get(a.password_env)
    if not password:
        raise CaptureError(f"--password-env {a.password_env}: that environment variable is not set")
    return password


def _prove(b, proof):
    b.go(proof["path"])
    deadline = time.monotonic() + PROOF_SECONDS
    while time.monotonic() < deadline:
        if b.ev(f"document.documentElement.outerHTML.includes({json.dumps(proof['text'])})"):
            return
        time.sleep(0.3)
    raise CaptureError(f"refusing: {b.base}{proof['path']} does not contain {proof['text']!r}, which the settings "
                       "name as the proof that this is a test copy")


def _sign_in(b, form, user, password):
    b.rules.signing_in = True
    try:
        b.go(form["path"])
        b.wait(form["user"])
        there = b.ev("location.origin")
        if rules.origin(there) != rules.origin(b.base):
            raise CaptureError(f"refusing to sign in: {form['path']} leads to {there}, which is not {b.base}")
        b.type(form["user"], user)
        b.wait(form["password"])
        b.type(form["password"], password)
        b.click(form["submit"])
        try:
            b.wait(form["done"], timeout=30)
        except CaptureError:
            refused = f" Requests refused: {', '.join(b.refused)}." if b.refused else ""
            raise CaptureError(f"sign-in as {user!r} did not finish: {form['done']!r} never appeared. Check the user, "
                               f"the password and guide.signIn in the settings.{refused}")
    finally:
        b.rules.signing_in = False


def connect(a, out=None, decide=None):
    """Check everything, open the browser, sign in; returns the Browser. Use it in a with block.

    decide(request) may allow a request the settings refuse: see rules.Rules.
    """
    path = a.config or settings.find()
    guide = settings.load(path).get("guide", {})
    # Said on every run: from another folder the file is not found, and its refusals with it.
    print(f"settings: {os.path.abspath(path)}" if path else "settings: none found in this folder or above it", file=sys.stderr)
    base = (a.base or guide.get("baseUrl") or "").rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise CaptureError("no address: pass --base http://… or set guide.baseUrl in the settings")
    if out:
        guard_out.check(out)
    if not rules.is_local(base):
        if not a.allow_remote:
            raise CaptureError(f"refusing: {base} is not on this machine. Capture from a local copy, or pass "
                               "--allow-remote on this run")
        print(f"--allow-remote: capturing from {base}", file=sys.stderr)
    form = guide.get("signIn")
    password = None
    if a.user:
        if not form:
            raise CaptureError("--user needs guide.signIn in the settings, or sign in from the capture script")
        password = _password(a)
    guard = rules.Rules(base, guide.get("allowRequests", ()), guide.get("refuseRequests", ()),
                        (form or {}).get("requests", ()), decide, a.allow_remote)
    b = Browser(base, guard, out, a.browser, guide.get("hide", ()), guide.get("allowSockets", False))
    try:
        # Before the sign-in, so that a system that is not the test copy never gets the password.
        if "testCopyProof" in guide:
            _prove(b, guide["testCopyProof"])
        if a.user:
            _sign_in(b, form, a.user, password)
    except BaseException:
        b.close()
        raise
    return b


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_args(p)
    p.add_argument("--check", action="store_true", help="open the application, prove, sign in, report, exit")
    a = p.parse_args()
    if not a.check:
        p.print_help()
        return 0
    try:
        with connect(a) as b:
            if not a.user:
                b.go("/")
            print(f"ok: {b.base}, page {b.ev('document.title')!r}, " + (f"signed in as {a.user}" if a.user else "not signed in"))
    except ERRORS as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
