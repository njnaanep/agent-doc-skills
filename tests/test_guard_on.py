import unittest

import channels
import support


class GuardOnTest(unittest.TestCase):
    def test_no_write_reaches_the_server(self):
        for name, seen, tried in channels.each(guarded=True):
            with self.subTest(channel=name):
                self.assertEqual(seen, [])
                self.assertTrue(tried, f"{name}: nothing was tried")

    def test_sockets_open_when_the_settings_allow_them(self):
        seen, _ = channels.reaches(support.CHANNELS["socket"], True, sockets=True)
        self.assertEqual(seen, [("SOCKET", "/write/socket")])


if __name__ == "__main__":
    unittest.main()
