"""Finding a browser on each system. Only the choice is tested; the other tests start the one
that is installed."""

import os
import unittest
from unittest import mock

import support  # noqa: F401
import cdp


def find(platform, installed, override=None, env=None, commands=()):
    with mock.patch.object(cdp.sys, "platform", platform), \
            mock.patch.object(cdp.os.path, "isfile", lambda p: p in installed), \
            mock.patch.object(cdp.shutil, "which", lambda c: f"/usr/bin/{c}" if c in commands else None), \
            mock.patch.dict(os.environ, {"DOC_SKILLS_BROWSER": env or ""}):
        return cdp.find_browser(override)


class FindBrowserTest(unittest.TestCase):
    def test_the_argument_wins_over_the_variable(self):
        self.assertEqual(find("linux", {"/a", "/b"}, override="/a", env="/b"), "/a")
        self.assertEqual(find("linux", {"/a", "/b"}, env="/b"), "/b")

    def test_a_named_browser_must_exist(self):
        for how in ({"override": "/x"}, {"env": "/x"}):
            with self.assertRaisesRegex(cdp.BrowserError, "is not a file"):
                find("linux", {"/usr/bin/chromium"}, commands=("chromium",), **how)

    def test_mac_and_linux(self):
        self.assertEqual(find("darwin", {cdp.MAC_PATHS[1]}), cdp.MAC_PATHS[1])
        self.assertEqual(find("linux", {"/usr/bin/chromium"}, commands=("chromium",)), "/usr/bin/chromium")

    def test_none(self):
        with self.assertRaisesRegex(cdp.BrowserError, "pass --browser"):
            find("linux", set())


if __name__ == "__main__":
    unittest.main()
