"""A headless Chromium browser over the DevTools Protocol, on the Python standard library alone.

    python cdp.py --selftest [--browser PATH]

Imported by the other scripts for launch(), add_browser_arg(), print_to_pdf() and the page sizes.
"""

import argparse
import base64
import hashlib
import html
import json
import os
import pathlib
import queue
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlparse

# Any Chromium browser speaks the protocol. The first one found is used, in this order.
WINDOWS_APPS = ("msedge.exe", "chrome.exe", "chromium.exe", "brave.exe")
WINDOWS_PATHS = (
    r"Microsoft\Edge\Application\msedge.exe",
    r"Google\Chrome\Application\chrome.exe",
    r"Chromium\Application\chrome.exe",
    r"BraveSoftware\Brave-Browser\Application\brave.exe",
)
MAC_PATHS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
)
COMMANDS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
            "microsoft-edge", "microsoft-edge-stable", "brave-browser")

# The debugging port listens on IPv4 only. "localhost" also resolves to ::1, and on Windows a
# refused connect is retried for about two seconds before falling through to IPv4, on every request.
HOST = socket.gethostbyname("localhost")

WS_GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class BrowserError(Exception):
    pass


class CDPError(Exception):
    pass


def _windows_browsers():
    import winreg
    for app in WINDOWS_APPS:
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{app}") as key:
                    yield os.path.expandvars(winreg.QueryValueEx(key, "")[0]).strip('"')
            except OSError:
                continue
    for root in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        if os.environ.get(root):
            for path in WINDOWS_PATHS:
                yield os.path.join(os.environ[root], path)


def find_browser(override=None):
    """An explicit --browser wins, then DOC_SKILLS_BROWSER, then what is installed."""
    for name, path in (("--browser", override), ("DOC_SKILLS_BROWSER", os.environ.get("DOC_SKILLS_BROWSER"))):
        if path:
            if not os.path.isfile(path):
                raise BrowserError(f"{name} is not a file: {path}")
            return path
    if sys.platform == "win32":
        candidates = _windows_browsers()
    elif sys.platform == "darwin":
        candidates = MAC_PATHS
    else:
        candidates = filter(None, map(shutil.which, COMMANDS))
    for path in candidates:
        if os.path.isfile(path):
            return path
    raise BrowserError("no Chromium browser found (Edge, Chrome, Chromium or Brave); pass --browser <path to it>")


def add_browser_arg(parser):
    parser.add_argument("--browser", metavar="PATH", help="a Chromium browser to use instead of the first one found")


def _mask(data, key):
    n = len(data)
    if not n:
        return data
    k = (key * (n // 4 + 1))[:n]
    return (int.from_bytes(data, "big") ^ int.from_bytes(k, "big")).to_bytes(n, "big")


class _Waiter:
    def __init__(self, method=None, session=None):
        self.method = method
        self.session = session
        self.event = threading.Event()
        self.value = None
        self.error = None

    def settle(self, value=None, error=None):
        self.value, self.error = value, error
        self.event.set()

    def wait(self, timeout=60):
        if not self.event.wait(timeout):
            raise CDPError(f"timed out after {timeout}s waiting for {self.method or 'a reply'}")
        if self.error:
            raise self.error
        return self.value


class Client:
    """One WebSocket to the browser. Every page, frame and worker is a session on it, named by its
    id; None is the browser itself. send() blocks for the reply; once() waits for an event of one
    session; on() calls back with (params, session) on every event of a method."""

    def __init__(self, ws_url, timeout=10):
        u = urlparse(ws_url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=timeout)
        key = base64.b64encode(os.urandom(16))
        self.sock.sendall(
            f"GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key.decode()}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n".encode()
        )
        self.rfile = self.sock.makefile("rb")
        head = b""
        while not head.endswith(b"\r\n\r\n"):
            line = self.rfile.readline()
            if not line:
                raise CDPError("CDP handshake: connection closed")
            head += line
        status = head.split(b"\r\n", 1)[0]
        if b" 101 " not in status + b" ":
            raise CDPError(f"CDP handshake refused: {status.decode(errors='replace')}")
        accept = base64.b64encode(hashlib.sha1(key + WS_GUID).digest())
        if accept not in head:
            raise CDPError("CDP handshake: bad Sec-WebSocket-Accept")
        self.sock.settimeout(None)

        self._send_lock = threading.Lock()
        self._lock = threading.Lock()
        self._next = 0
        self._pending = {}
        self._waiters = []
        self._listeners = {}
        self._events = None
        self._dead = None
        self.ended = None  # called once the connection has ended, whoever ended it
        threading.Thread(target=self._read_loop, daemon=True).start()

    # Without this, a socket that dies leaves every in-flight call blocked until its timeout and
    # every later send() writing into a corpse, which looks like a frozen page with no error.
    def _die(self, why):
        with self._lock:
            if self._dead:
                return
            self._dead = CDPError(f"CDP socket {why}")
            pending, self._pending = list(self._pending.values()), {}
            waiters, self._waiters = self._waiters, []
            if self._events is not None:
                self._events.put(None)
        if self.ended:
            self.ended()
        for w in pending + waiters:
            w.settle(error=self._dead)

    def _read(self, n):
        data = self.rfile.read(n)
        if len(data) < n:
            raise EOFError
        return data

    def _write_frame(self, opcode, payload):
        n = len(payload)
        if n < 126:
            head = struct.pack("!BB", 0x80 | opcode, 0x80 | n)
        elif n < 1 << 16:
            head = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, n)
        else:
            head = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, n)
        key = os.urandom(4)
        with self._send_lock:
            self.sock.sendall(head + key + _mask(payload, key))

    # Server frames can be many megabytes (a settings-form onchange with the Network domain on
    # runs past 5 MB) and may arrive fragmented, with control frames interleaved.
    def _read_loop(self):
        parts = []
        try:
            while True:
                b0, b1 = self._read(2)
                fin, opcode, n = b0 & 0x80, b0 & 0x0F, b1 & 0x7F
                if n == 126:
                    n = struct.unpack("!H", self._read(2))[0]
                elif n == 127:
                    n = struct.unpack("!Q", self._read(8))[0]
                key = self._read(4) if b1 & 0x80 else None
                payload = self._read(n)
                if key:
                    payload = _mask(payload, key)
                if opcode == 0x8:
                    code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else ""
                    self._die(f"closed {code}".strip())
                    return
                if opcode == 0x9:
                    self._write_frame(0xA, payload)
                    continue
                if opcode == 0xA:
                    continue
                parts.append(payload)
                if fin:
                    message, parts = b"".join(parts), []
                    self._dispatch(json.loads(message))
        except Exception as e:
            self._die(f"errored ({type(e).__name__})" if not isinstance(e, EOFError) else "closed")
        finally:
            self.rfile.close()

    def _dispatch(self, msg):
        with self._lock:
            if "id" in msg:
                w = self._pending.pop(msg["id"], None)
                matched = [w] if w else []
            elif "method" in msg:
                key = (msg["method"], msg.get("sessionId"))
                matched = [w for w in self._waiters if (w.method, w.session) == key]
                self._waiters = [w for w in self._waiters if (w.method, w.session) != key]
                for cb in self._listeners.get(msg["method"], ()):
                    self._events.put((cb, msg["method"], msg.get("params", {}), msg.get("sessionId")))
            else:
                matched = []
        for w in matched:
            if "error" in msg:
                w.settle(error=CDPError(msg["error"].get("message", str(msg["error"]))))
            else:
                w.settle(msg.get("result", msg.get("params")))

    def send(self, method, params=None, timeout=120, session=None):
        w = _Waiter(method, session)
        with self._lock:
            if self._dead:
                raise self._dead
            self._next += 1
            msg_id = self._next
            self._pending[msg_id] = w
        msg = {"id": msg_id, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self._write_frame(0x1, json.dumps(msg).encode())
        return w.wait(timeout)

    def once(self, method, session=None):
        """Register before triggering: loaded = page.once("Page.loadEventFired"); navigate; loaded.wait()."""
        w = _Waiter(method, session)
        with self._lock:
            if self._dead:
                raise self._dead
            self._waiters.append(w)
        return w

    def on(self, method, callback):
        """callback(params, session) for every `method` event until the socket dies. Register before
        enabling the domain. Callbacks run one at a time, in arrival order, on one worker thread,
        so a callback may send(); run on the read loop it would wait for a reply only that loop
        can read."""
        with self._lock:
            if self._dead:
                raise self._dead
            self._listeners.setdefault(method, []).append(callback)
            if self._events is None:
                self._events = queue.SimpleQueue()
                threading.Thread(target=self._run_listeners, daemon=True).start()

    def _run_listeners(self):
        while True:
            item = self._events.get()
            if item is None:
                return
            cb, method, params, session = item
            try:
                cb(params, session)
            except Exception as e:
                print(f"cdp: {method} listener failed: {type(e).__name__}: {e}", file=sys.stderr)

    def close(self):
        try:
            self._write_frame(0x8, struct.pack("!H", 1000))
        except OSError:
            pass
        # shutdown() ends the read loop's blocking read; the reader closes its own file.
        for end in (lambda: self.sock.shutdown(socket.SHUT_RDWR), self.sock.close):
            try:
                end()
            except OSError:
                pass


class Page:
    """The client, bound to one page's session."""

    def __init__(self, client, session):
        self.client = client
        self.session = session

    def send(self, method, params=None, timeout=120):
        return self.client.send(method, params, timeout, self.session)

    def once(self, method):
        return self.client.once(method, self.session)


PROFILE = "doc-skills-profile-"


def _sweep(older_than=600):
    """Windows only: delete profiles that were left behind. keep.py deletes its own, unless it is
    killed together with the script; on other systems it runs in a session of its own."""
    for name in os.listdir(tempfile.gettempdir()):
        path = os.path.join(tempfile.gettempdir(), name)
        try:
            if name.startswith(PROFILE) and time.time() - os.path.getmtime(path) > older_than:
                os.rename(path, path + "-old")  # refused while a browser has files open in it
                shutil.rmtree(path + "-old", ignore_errors=True)
        except OSError:
            pass


class Browser:
    """A headless browser on a throwaway profile, with one page. Use as a context manager."""

    def __init__(self, browser=None, args=()):
        self.path = find_browser(browser)
        if sys.platform == "win32":
            _sweep()
        self.profile = tempfile.mkdtemp(prefix=PROFILE)
        self.keeper = subprocess.Popen(
            [
                sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "keep.py"), self.profile,
                self.path,
                "--headless=new",
                # The browser takes a free port itself and writes it into the profile. A port chosen here
                # could be taken by another program first, and the browser would then share it.
                "--remote-debugging-port=0",
                # Chromium 111+ answers a CDP handshake from an untrusted Origin with a 403.
                "--remote-allow-origins=*",
                f"--user-data-dir={self.profile}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-extensions",
                "--disable-gpu",
                # A browser started by root, as in a container, refuses to run with its sandbox.
                *(["--no-sandbox"] if hasattr(os, "geteuid") and os.geteuid() == 0 else []),
                *args,
                "about:blank",
            ],
            start_new_session=sys.platform != "win32",
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            self.client = Client(self._address())
            self.target = next(t["targetId"] for t in self.client.send("Target.getTargets")["targetInfos"]
                               if t["type"] == "page")
            self.page = self.attach(self.target)
        except BaseException:
            self._end()
            raise

    def _address(self):
        # Long, because a busy or slow machine can need half a minute for the first start.
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if self.keeper.poll() is not None:
                raise BrowserError(f"the browser could not be started: {self.path}")
            try:
                with open(os.path.join(self.profile, "DevToolsActivePort"), encoding="ascii") as f:
                    port, path = f.read().split()
                return f"ws://{HOST}:{int(port)}{path}"
            except (OSError, ValueError):  # not there yet, or half written
                time.sleep(0.05)
        raise BrowserError("the browser refused the remote-debugging port; on a managed machine, check its "
                           f"RemoteDebuggingAllowed policy, and on Linux whether the browser is a snap (browser: {self.path})")

    def attach(self, target):
        params = {"targetId": target, "flatten": True}
        return Page(self.client, self.client.send("Target.attachToTarget", params)["sessionId"])

    def _end(self):
        # keep.py stops the browser and deletes the profile once its standard input ends.
        try:
            self.keeper.stdin.close()
            self.keeper.wait(15)
        except (OSError, subprocess.TimeoutExpired):
            pass

    def close(self):
        try:
            self.client.send("Browser.close", timeout=3)
        except Exception:
            pass
        self.client.close()
        self._end()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def launch(browser=None, args=()):
    return Browser(browser, args)


def footer_template(title):
    """Document title left, page count right, for the markdown PDF."""
    return (
        '<div style="width:100%;font-family:\'Segoe UI\',sans-serif;font-size:8px;'
        'color:#5a6069;padding:0 0.75in;display:flex;justify-content:space-between;">'
        f"<span>{html.escape(title)}</span>"
        '<span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span>'
        "</div>"
    )


PAPER_SIZES = {"letter": (8.5, 11), "a4": (8.27, 11.69)}


def paper(size):
    """printToPDF parameters for the markdown PDF. At these margins the column is about 7in wide."""
    width, height = PAPER_SIZES[size]
    return {
        # Chromium builds the PDF outline from the headings. A browser too old for these parameters
        # makes printToPDF throw, which is wanted: a bookmarkless PDF looks fine and navigates badly.
        "generateTaggedPDF": True,
        "generateDocumentOutline": True,
        "printBackground": True,
        "paperWidth": width,
        "paperHeight": height,
        "marginTop": 0.7,
        "marginBottom": 0.75,
        "marginLeft": 0.75 if size == "letter" else 0.63,
        "marginRight": 0.75 if size == "letter" else 0.63,
        "displayHeaderFooter": True,
        "headerTemplate": "<span></span>",
    }


def print_to_pdf(page, html_path, params):
    """Load a local HTML file, wait for its fonts and images, print it; returns the PDF bytes."""
    page.send("Page.enable")
    loaded = page.once("Page.loadEventFired")
    page.send("Page.navigate", {"url": pathlib.Path(html_path).resolve().as_uri()})
    loaded.wait(60)
    page.send("Runtime.evaluate", {
        "expression": "Promise.all([document.fonts.ready, ...[...document.images].map(i => i.decode().catch(() => null))])",
        "awaitPromise": True})
    time.sleep(0.5)
    return base64.b64decode(page.send("Page.printToPDF", params, timeout=300)["data"])


def pdf_pages(data):
    return len(re.findall(rb"/Type\s*/Page(?![A-Za-z])", data))


def _selftest(browser):
    with launch(browser) as b:
        b.page.send("Page.enable")
        href = b.page.send("Runtime.evaluate", {"expression": "location.href", "returnByValue": True})
        png = base64.b64decode(b.page.send("Page.captureScreenshot", {"format": "png"})["data"])
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise CDPError("selftest: screenshot is not a PNG")
    width, height = struct.unpack("!II", png[16:24])
    out = os.path.join(tempfile.gettempdir(), "click-path-guide-selftest.png")
    with open(out, "wb") as f:
        f.write(png)
    print(f"selftest ok: {b.path}")
    print(f"  page {href['result']['value']}, screenshot {width}x{height} -> {out}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--selftest", action="store_true", help="open the browser on a blank page, take a screenshot, exit")
    add_browser_arg(p)
    a = p.parse_args()
    if not a.selftest:
        p.print_help()
        return 0
    try:
        _selftest(a.browser)
    except (BrowserError, CDPError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
