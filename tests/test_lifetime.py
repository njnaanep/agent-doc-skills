"""The guard must hold for as long as the browser runs. A browser releases every request it was
told to hold back once nobody is connected to it any more."""

import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import support
import capture
import cdp
import rules

TIMER = "setInterval(() => fetch('/write/timer', {method: 'POST'}).catch(() => {}), 100); 0"
CHILD = f"""
import sys, time
sys.path.insert(0, {str(support.GUIDE / 'scripts')!r})
import capture, rules
b = capture.Browser(sys.argv[1], rules.Rules(sys.argv[1]))
b.go("/home")
b.ev({TIMER!r})
while not b.refused:
    time.sleep(0.05)
print(b._process.profile, flush=True)
time.sleep(60)
"""


class LifetimeTest(unittest.TestCase):
    def setUp(self):
        self.app = support.App()
        self.addCleanup(self.app.stop)

    def test_nothing_is_written_after_the_capture_is_killed(self):
        child = subprocess.Popen([sys.executable, "-c", CHILD, self.app.base], stdout=subprocess.PIPE, text=True)
        with child:
            profile = pathlib.Path(child.stdout.readline().strip())
            self.assertTrue(profile.is_dir())
            child.kill()
        deadline = time.monotonic() + 20
        while profile.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertFalse(profile.exists(), "the browser or its profile was left behind")
        self.assertEqual(self.app.seen, [])

    def test_nothing_is_written_while_the_browser_closes(self):
        b = capture.Browser(self.app.base, rules.Rules(self.app.base))
        end = b._process.close

        def slowly():  # as when the browser does not answer, and is left alone until it is stopped
            b._process.client.close()
            time.sleep(1.5)
            end()
        with mock.patch.object(b._process, "close", slowly):
            b.go("/home")
            b.ev(TIMER)
            while not b.refused:
                time.sleep(0.05)
            b.close()
        self.assertEqual(self.app.seen, [])

    def test_nothing_is_written_when_the_connection_to_the_browser_breaks(self):
        with capture.Browser(self.app.base, rules.Rules(self.app.base)) as b:
            b.go("/home")
            b.ev(TIMER)
            while not b.refused:
                time.sleep(0.05)
            b._process.client.close()
            time.sleep(1.5)
        self.assertEqual(self.app.seen, [])

    @unittest.skipUnless(sys.platform == "win32", "only Windows leaves profiles behind")
    def test_profiles_left_behind_are_deleted_and_those_in_use_are_not(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(cdp.tempfile, "gettempdir", lambda: temp):
            folders = [pathlib.Path(temp, cdp.PROFILE + name) for name in ("left", "used", "new")] + [pathlib.Path(temp, "other")]
            for folder in folders:
                folder.mkdir()
                (folder / "file").write_text("x", encoding="utf-8")
                if folder.name != cdp.PROFILE + "new":
                    os.utime(folder, (1, 1))
            with open(folders[1] / "file", "rb"):
                cdp._sweep()
            self.assertEqual([f.exists() for f in folders], [False, True, True, True])

    def test_a_port_that_another_program_takes_first(self):
        start = subprocess.Popen

        def late(command, **more):
            port = next(int(a.split("=")[1]) for a in command if a.startswith("--remote-debugging-port="))
            if port:
                taken = socket.create_server(("127.0.0.1", port))
                self.addCleanup(taken.close)
            return start(command, **more)
        with mock.patch.object(cdp.subprocess, "Popen", late), cdp.launch() as b:
            self.assertEqual(b.page.send("Runtime.evaluate", {"expression": "1 + 1"})["result"]["value"], 2)

    def test_a_proxy_in_the_environment_is_not_used(self):
        with mock.patch.dict(os.environ, HTTP_PROXY="http://127.0.0.1:9", http_proxy="http://127.0.0.1:9", NO_PROXY="", no_proxy=""):
            with capture.Browser(self.app.base, rules.Rules(self.app.base)) as b:
                b.go("/home")
                self.assertEqual(b.ev("location.pathname"), "/home")


if __name__ == "__main__":
    unittest.main()
