import unittest

import channels


class GuardOffTest(unittest.TestCase):
    def test_every_write_reaches_the_server(self):
        for name, seen, _ in channels.each(guarded=False):
            with self.subTest(channel=name):
                self.assertTrue(seen, f"{name} proves nothing: its write never arrives")


if __name__ == "__main__":
    unittest.main()
