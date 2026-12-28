"""The example capture script, run as a user runs it, on an application without a settings file."""

import pathlib
import subprocess
import sys
import tempfile
import unittest

import support


class ExampleTest(unittest.TestCase):
    def test_the_example_runs(self):
        app = support.App()
        self.addCleanup(app.stop)
        with tempfile.TemporaryDirectory() as folder:
            script = support.GUIDE / "examples" / "capture_example.py"

            def run(*args):
                return subprocess.run([sys.executable, str(script), "--base", app.base, "--out", folder, *args],
                                      capture_output=True, text=True, encoding="utf-8", cwd=folder, timeout=120)
            r = run()
            self.assertEqual(r.returncode, 0, r.stderr)
            # Piped output has the system's own encoding unless the script sets one.
            self.assertIn("Test application → ₱", r.stdout)
            self.assertEqual({p.name for p in pathlib.Path(folder).iterdir()}, {"screen.png", "target.png"})
            r = run("--path", "no-slash")
            self.assertEqual((r.returncode, "\nerror: " in r.stderr), (1, True), r.stderr)


if __name__ == "__main__":
    unittest.main()
