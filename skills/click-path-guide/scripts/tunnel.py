"""The browser's only way to the network: a SOCKS5 proxy inside the capture's own process.

The browser keeps running when that process is killed, and lets go of every request it was holding
back. With its connections made here, they end at the same moment. It carries bytes and looks at
nothing: rules.py decides what may be sent.
"""

import queue
import socket
import struct
import threading
import time

HOST = "127.0.0.1"


def _exactly(sock, n):
    data = b""
    while len(data) < n:
        part = sock.recv(n - len(data))
        if not part:
            raise OSError("closed")
        data += part
    return data


def _connect(host, port):
    # Names such as app.localhost are this machine to a browser, but not to every resolver.
    if host.rstrip(".").lower().endswith(".localhost"):
        host = "localhost"
    found = list({info[4][0]: info for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}.values())
    # All at once, as browsers do: "localhost" has two addresses, a server often listens on one,
    # and on Windows the refusal of the other takes two seconds.
    results = queue.SimpleQueue()

    def attempt(n, family, kind, protocol, _, address):
        sock = None
        try:
            sock = socket.socket(family, kind, protocol)
            sock.settimeout(30)
            sock.connect(address)
            results.put((n, sock))
        except OSError as e:
            if sock:
                sock.close()
            results.put((n, e))

    for n, info in enumerate(found):
        threading.Thread(target=attempt, args=(n, *info), daemon=True).start()
    waiting, connected, error, until = set(range(len(found))), {}, None, None
    while waiting:
        # Once one is there, an earlier address gets a moment more: which of two servers answers
        # must not be a matter of chance.
        if connected and not any(n < min(connected) for n in waiting):
            break
        try:
            n, result = results.get(timeout=max(0, until - time.monotonic()) if connected else None)
        except queue.Empty:
            break
        waiting.discard(n)
        if isinstance(result, OSError):
            error = result
        else:
            connected[n] = result
            until = until or time.monotonic() + 0.25
    if not connected:
        raise error
    chosen = connected.pop(min(connected))
    for sock in connected.values():
        sock.close()
    if waiting:
        threading.Thread(target=_close_late, args=(results, len(waiting)), daemon=True).start()
    return chosen


def _close_late(results, left):
    for _ in range(left):
        late = results.get()[1]
        if isinstance(late, socket.socket):
            late.close()


class Tunnel:
    def __init__(self):
        self._lock = threading.Lock()
        self._open = set()
        self._closed = False
        self._chosen = {}  # (host, port): [a lock, the address that answered]
        self._server = socket.create_server((HOST, 0), backlog=128)
        self.port = self._server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                client, _ = self._server.accept()
            except OSError:  # closed, or something that passes, such as a caller that gave up
                if self._closed:
                    return
                time.sleep(0.05)
                continue
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _reach(self, host, port):
        """Every connection to one name goes to the same address, so that the proof, the password
        and the pictures belong to one server."""
        with self._lock:
            entry = self._chosen.setdefault((host.lower(), port), [threading.Lock(), None])
        with entry[0]:
            if entry[1] is None:
                sock = _connect(host, port)
                entry[1] = sock.getpeername()[0]
                return sock
        return _connect(entry[1], port)

    def _keep(self, sock):
        with self._lock:
            if not self._closed:
                self._open.add(sock)
                return
        sock.close()
        raise OSError("closed")

    def _drop(self, *socks):
        for sock in socks:
            with self._lock:
                self._open.discard(sock)
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()

    def _serve(self, client):
        server = None
        try:
            self._keep(client)
            client.settimeout(30)
            _exactly(client, _exactly(client, 2)[1])  # the ways to sign in it offers; none is needed
            client.sendall(b"\x05\x00")
            _, command, _, kind = _exactly(client, 4)
            if kind == 1:
                host = socket.inet_ntop(socket.AF_INET, _exactly(client, 4))
            elif kind == 4:
                host = socket.inet_ntop(socket.AF_INET6, _exactly(client, 16))
            else:
                host = _exactly(client, _exactly(client, 1)[0]).decode("ascii")
            port = struct.unpack("!H", _exactly(client, 2))[0]
            try:
                if command != 1:  # 1 connects; the others listen, or carry datagrams
                    raise OSError("not supported")
                server = self._reach(host, port)
                self._keep(server)
            except OSError:
                client.sendall(b"\x05\x05\x00\x01" + bytes(6))
                return
            client.sendall(b"\x05\x00\x00\x01" + bytes(6))
            client.settimeout(None)
            server.settimeout(None)
            back = threading.Thread(target=self._pump, args=(server, client), daemon=True)
            back.start()
            self._pump(client, server)
            back.join()
        except OSError:
            pass
        finally:
            self._drop(client, *([server] if server else []))

    @staticmethod
    def _pump(source, target):
        try:
            while data := source.recv(65536):
                target.sendall(data)
        except OSError:
            pass
        # Pass the end on, and only that: the other direction may still be busy.
        try:
            target.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    def close(self):
        """Ends every connection. Nothing the browser sends afterwards leaves it."""
        with self._lock:
            self._closed = True
            still_open = list(self._open)
        try:
            self._server.shutdown(socket.SHUT_RDWR)  # without this, Linux goes on accepting
        except OSError:
            pass
        self._server.close()
        self._drop(*still_open)
