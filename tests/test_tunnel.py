import socket
import struct
import time
import unittest
from unittest import mock

import support
import tunnel


class TunnelTest(unittest.TestCase):
    def setUp(self):
        self.app = support.App()
        self.addCleanup(self.app.stop)
        self.tunnel = tunnel.Tunnel()
        self.addCleanup(self.tunnel.close)

    def ask(self, host, port, command=1):
        s = socket.create_connection((tunnel.HOST, self.tunnel.port), timeout=10)
        self.addCleanup(s.close)
        s.sendall(b"\x05\x01\x00")
        self.assertEqual(s.recv(2), b"\x05\x00")
        s.sendall(struct.pack("!BBBBB", 5, command, 0, 3, len(host)) + host.encode() + struct.pack("!H", port))
        return s, s.recv(10)[1]

    def get(self, s):
        s.sendall(b"GET /home HTTP/1.1\r\nHost: x\r\n\r\n")
        return s.recv(12)

    def test_it_carries_a_connection_at_once(self):
        # The test server listens on one of the two addresses that "localhost" has.
        for host in ("127.0.0.1", "localhost", "app.localhost"):
            begun = time.monotonic()
            s, answer = self.ask(host, self.app.port)
            self.assertEqual((answer, self.get(s)), (0, b"HTTP/1.0 200"), host)
            self.assertLess(time.monotonic() - begun, 1.5, host)

    def test_two_servers_on_one_port(self):
        """Every connection to a name reaches the same one, also after another could answer first."""
        def server(family, address):
            s = socket.socket(family, socket.SOCK_STREAM)
            self.addCleanup(s.close)
            if family == socket.AF_INET6:
                s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            s.bind(address)
            s.listen(50)
            return s
        four = server(socket.AF_INET, ("127.0.0.1", 0))
        port = four.getsockname()[1]
        server(socket.AF_INET6, ("::1", port))
        first = socket.getaddrinfo("localhost", port, type=socket.SOCK_STREAM)[0][4][0]
        for _ in range(12):
            sock = tunnel._connect("localhost", port)
            self.addCleanup(sock.close)
            self.assertEqual(sock.getpeername()[0], first)
        reached = [self.tunnel._reach("127.0.0.1", port), *(self.tunnel._reach("LOCALHOST", port) for _ in range(3))]
        for sock in reached:
            self.addCleanup(sock.close)
        self.assertEqual([s.getpeername()[0] for s in reached], ["127.0.0.1", first, first, first])

    def test_a_server_that_is_not_there(self):
        def no_ipv6(family, *more, real=socket.socket):
            if family == socket.AF_INET6:
                raise OSError("not supported")
            return real(family, *more)
        port = self.app.port
        self.app.stop()
        with mock.patch.object(tunnel.socket, "socket", no_ipv6), self.assertRaises(OSError):
            tunnel._connect("localhost", port)

    def test_what_it_cannot_do_is_answered(self):
        self.assertNotEqual(self.ask("127.0.0.1", 1)[1], 0)
        self.assertNotEqual(self.ask("127.0.0.1", self.app.port, command=3)[1], 0)

    def test_closing_ends_what_is_open(self):
        s, _ = self.ask("127.0.0.1", self.app.port)
        self.tunnel.close()
        try:
            self.assertEqual(self.get(s), b"")
        except OSError:
            pass
        self.assertEqual(self.app.gets, [])
        with self.assertRaises(OSError):
            socket.create_connection((tunnel.HOST, self.tunnel.port), timeout=5)


if __name__ == "__main__":
    unittest.main()
