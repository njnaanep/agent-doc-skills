"""The builders and the page viewer, run as a user runs them."""

import base64
import pathlib
import re
import struct
import subprocess
import sys
import tempfile
import unittest

import support

SCRIPTS = support.GUIDE / "scripts"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8Dwn4EIwDiqkL4KAUT2BBGzM0WmAAAAAElFTkSuQmCC")


def run(script, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", timeout=120)


def page_sizes(pdf):
    boxes = re.findall(rb"/MediaBox\s*\[\s*0 0 ([\d.]+) ([\d.]+)", pathlib.Path(pdf).read_bytes())
    return {(round(float(w)), round(float(h))) for w, h in boxes}


class OutputsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        for name in ("open_app.png", "list.png"):
            (self.root / name).write_bytes(PNG)

    def guide(self, change=lambda s: s):
        template = (support.GUIDE / "assets" / "guide-template.html").read_text(encoding="utf-8")
        path = self.root / "guide.html"
        path.write_text(change(template), encoding="utf-8")
        return path

    def test_the_self_test(self):
        self.assertIn("ok", self.ok(run("cdp.py", "--selftest")).stdout.lower())

    def test_a_picture_with_a_space_or_an_accent_in_its_name(self):
        (self.root / "größe list.png").write_bytes(PNG)
        (self.root / "g.md").write_text("# G\n\n![List](größe%20list.png)\n", encoding="utf-8")
        self.ok(run("build_md.py", self.root / "g.md", "--out", self.root))

    def assertA4(self, pdf):
        sizes = page_sizes(pdf)
        self.assertTrue(sizes)
        for width, height in sizes:
            self.assertAlmostEqual(width, 595, delta=1)
            self.assertAlmostEqual(height, 842, delta=1)

    def ok(self, r):
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def test_html_guide_to_pdf_to_pictures(self):
        r = self.ok(run("build_pdf.py", self.guide(), "--out", self.root, "--name", "g", "--paper", "a4"))
        self.assertIn("[App name]", r.stderr)
        self.assertA4(self.root / "g.pdf")
        self.assertIn("data:image/png;base64,", (self.root / "g.html").read_text(encoding="utf-8"))
        self.ok(run("look.py", self.root / "g.pdf", "--pages", "1"))
        picture = (self.root / "g-pages" / "page-01.png").read_bytes()
        width, height = struct.unpack("!II", picture[16:24])
        self.assertAlmostEqual(height / width, 842 / 595, delta=0.01)

    def test_the_default_paper_is_letter_and_the_settings_change_it(self):
        self.ok(run("build_pdf.py", self.guide(), "--out", self.root, "--name", "g"))
        self.assertEqual(page_sizes(self.root / "g.pdf"), {(612, 792)})
        config = self.root / "s.json"
        config.write_text('{"guide": {"paper": "a4"}}', encoding="utf-8")
        md = self.root / "m.md"
        md.write_text("# Title\n\n![Shot](list.png)\n", encoding="utf-8")
        self.ok(run("build_md.py", md, "--out", self.root, "--config", config))
        self.assertA4(self.root / "m.pdf")

    def test_mistakes_stop_the_build(self):
        for change, text in ((lambda s: s.replace("list.png", "gone.png"), "image not found"),
                             (lambda s: s.replace("<!--STYLE-->", ""), "<!--STYLE-->")):
            r = run("build_pdf.py", self.guide(change), "--out", self.root)
            self.assertEqual(r.returncode, 2)
            self.assertIn(text, r.stderr)
        r = run("build_pdf.py", self.guide(), "--out", support.ROOT / "tests")
        self.assertIn("refusing --out", r.stderr)


if __name__ == "__main__":
    unittest.main()
