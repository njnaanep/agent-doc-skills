"""Shared by the tests: the skill folders on the path, and a local application that records what
reaches it."""

import http.server
import json
import pathlib
import socket
import sys
import threading

ROOT = pathlib.Path(__file__).resolve().parent.parent
GUIDE = ROOT / "skills" / "click-path-guide"
SUMMARY = ROOT / "skills" / "pr-summary"
sys.path[:0] = [str(GUIDE / "scripts"), str(SUMMARY / "scripts")]

HOME = """<!doctype html><meta charset="utf-8"><title>Test application → ₱</title>
<style>body{margin:0;font:16px sans-serif;padding:40px} .banner{background:#fc0;padding:8px}</style>
<div class="banner" id="copy">TEST COPY</div>
<h1>Parts</h1><button id="new">New part</button> <button class="row">Archive</button>
<label>Name <input id="name"></label><p id="state">ready</p>
<div id="tall" style="overflow-y:auto;height:200px"><div style="height:1500px">tall</div></div>
<script>
document.getElementById('new').addEventListener('click', () => { document.getElementById('state').textContent = 'clicked'; });
document.getElementById('name').addEventListener('input', e => { document.getElementById('state').textContent = 'typed ' + e.target.value; });
</script>"""

LOGIN = """<!doctype html><meta charset="utf-8"><title>Sign in</title><div id="copy">TEST COPY</div>
<form id="f"><input id="user"><input id="pass" type="password"><button type="submit">Sign in</button></form>
<script>
document.getElementById('f').addEventListener('submit', async e => {
  e.preventDefault();
  const r = await fetch('/api/login', {method: 'POST', body: JSON.stringify({u: user.value, p: pass.value})}).catch(() => null);
  if (r && r.ok) location.href = '/home'; else document.title = 'failed';
});
</script>"""

WORKER = "fetch('/write/%s', {method: 'POST', body: 'x'}).catch(() => {});"
SOCKET_WORKER = """try { new WebSocket('ws://' + location.host + '/write/worker-socket').onerror = () => postMessage(1); }
catch (e) { postMessage(1); }"""
SERVICE_WORKER = "self.addEventListener('install', e => e.waitUntil(fetch('/write/service-worker', {method: 'POST'})));"


class App(http.server.ThreadingHTTPServer):
    """`seen` holds (method, path) of every request that is a write or a socket, and a DATAGRAM
    for each one sent to the port that its pages know as window.datagrams."""

    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.port = self.server_address[1]
        self.base = f"http://localhost:{self.port}"
        self.other = f"http://127.0.0.1:{self.port}"  # another site, as the browser sees it
        self.seen = []
        self.gets = []
        self.datagrams = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.datagrams.bind(("127.0.0.1", 0))
        threading.Thread(target=self.serve_forever, daemon=True).start()
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        while True:
            try:
                self.datagrams.recvfrom(4096)
            except OSError:
                return
            self.seen.append(("DATAGRAM", ""))

    def stop(self):
        self.shutdown()
        self.server_close()
        self.datagrams.close()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _reply(self, body, kind="text/html; charset=utf-8", status=200, headers=()):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "*")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        self.server.gets.append(self.path)
        if self.headers.get("Upgrade", "").lower() == "websocket":
            self.server.seen.append(("SOCKET", path))
            return self._reply("no", status=400)
        if path == "/login":
            return self._reply(LOGIN)
        if path.endswith(".js"):
            name = path[1:-3]
            script = {"service-worker": SERVICE_WORKER, "worker-socket": SOCKET_WORKER}.get(name, WORKER % name)
            return self._reply(script, "text/javascript")
        if path == "/away":  # tests/test_capture.py answers for that name
            return self._reply("", status=302, headers=[("Location", f"http://app.example.com:{self.server.port}/landed")])
        if path == "/other-login":
            return self._reply("", status=302, headers=[("Location", self.server.other + "/login")])
        if path == "/csp":
            return self._reply("<img src='/x.png'>", headers=[("Content-Security-Policy", "img-src 'none'; report-uri /write/csp")])
        if path == "/frame":
            return self._reply("<script>fetch('/write/frame', {method: 'POST'}).catch(() => {});</script>")
        return self._reply(HOME + f"<script>window.datagrams = {self.server.datagrams.getsockname()[1]};</script>")

    def do_OPTIONS(self):
        self._reply("")

    def _write(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode("utf-8", "replace")
        self.server.seen.append((self.command, self.path))
        if self.path == "/redirect":
            return self._reply("", status=307, headers=[("Location", "/write/redirected")])
        if self.path == "/api/login":
            ok = json.loads(body) == {"u": "ana", "p": "s3cret-pass"}
            return self._reply("{}", "application/json", 200 if ok else 401)
        self._reply("{}", "application/json")

    do_POST = do_PUT = do_PATCH = do_DELETE = _write


# One write through every channel a page has. Each is an expression to evaluate in the page. What
# request interception never sees, a socket or a datagram, sets window.tried once it has failed.
FORM = ("(() => { const f = document.createElement('form'); f.method = 'post'; f.action = '%s';"
        " f.target = '%s'; document.body.append(f); f.submit(); })()")
CHANNELS = {
    "fetch": "fetch('/write/fetch', {method: 'POST', body: 'x'}).catch(() => {}); 0",
    "put": "fetch('/write/put', {method: 'PUT', body: 'x'}).catch(() => {}); 0",
    "delete": "fetch('/write/delete', {method: 'DELETE'}).catch(() => {}); 0",
    "xhr": "(() => { const x = new XMLHttpRequest(); x.open('POST', '/write/xhr'); x.send('x'); })()",
    "form": FORM % ("/write/form", "_self"),
    "beacon": "navigator.sendBeacon('/write/beacon', 'x'); 0",
    "keepalive": "fetch('/write/keepalive', {method: 'POST', body: 'x', keepalive: true}).catch(() => {}); 0",
    "unload": "addEventListener('pagehide', () => navigator.sendBeacon('/write/unload', 'x')); location.href = '/home?2'; 0",
    "popup": FORM % ("/write/popup", "_blank"),
    # The popup starts as an empty page, and a request sent from that is dropped when the real one loads.
    "popup-script": "(() => { const w = window.open('/home?p'); const timer = setInterval(() => {"
                    " if (w.location.pathname !== '/home' || w.document.readyState !== 'complete') return;"
                    " clearInterval(timer); w.fetch('/write/popup-script', {method: 'POST'}).catch(() => {}); }, 50); })()",
    "noopener": "(() => { const a = document.createElement('a'); a.href = '/frame'; a.target = '_blank';"
                " a.rel = 'noopener'; document.body.append(a); a.click(); })()",
    "iframe": "(() => { const f = document.createElement('iframe'); f.src = '/frame'; document.body.append(f); })()",
    "other-site-iframe": "(() => { const f = document.createElement('iframe'); f.src = location.href"
                         ".replace('localhost', '127.0.0.1').replace(/\\/home.*/, '/frame'); document.body.append(f); })()",
    "worker": "new Worker('/worker.js'); 0",
    "shared-worker": "new SharedWorker('/shared-worker.js'); 0",
    "service-worker": "navigator.serviceWorker.register('/service-worker.js').catch(() => {}); 0",
    "ping": "(() => { const a = document.createElement('a'); a.href = '/home?3'; a.ping = '/write/ping';"
            " document.body.append(a); a.click(); })()",
    "policy-report": "(() => { const f = document.createElement('iframe'); f.src = '/csp'; document.body.append(f); })()",
    "socket": "(() => { try { new WebSocket('ws://' + location.host + '/write/socket').onerror = () => { window.tried = true; }; }"
              " catch (e) { window.tried = true; } })()",
    "worker-socket": "new Worker('/worker-socket.js').onmessage = () => { window.tried = true; }; 0",
    "peer-connection": "(async () => { const c = window.peer = new RTCPeerConnection({iceServers: [{urls: 'stun:127.0.0.1:' + window.datagrams}]});"
                       " c.onicegatheringstatechange = () => { if (c.iceGatheringState === 'complete') window.tried = true; };"
                       " c.createDataChannel('x'); await c.setLocalDescription(); })(); 0",
    "web-transport": "(async () => { try { await new WebTransport('https://127.0.0.1:' + window.datagrams + '/x').ready; }"
                     " catch (e) { window.tried = true; } })(); 0",
}
