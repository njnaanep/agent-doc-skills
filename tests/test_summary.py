import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

import support
import check_summary

GOOD = """### Orders

- Sales can now copy an order instead of typing it again.
- Staff see who changed a price, and when.

### Reports

- Totals no longer count cancelled orders.

**What you need to do:** Tell the sales team by Friday.
"""


class SummaryTest(unittest.TestCase):
    def broken(self, text, expected, **more):
        found = check_summary.check(text, **more)
        self.assertEqual(len(found), 1, found)
        self.assertIn(expected, found[0])

    def test_a_good_one_passes(self):
        self.assertEqual(check_summary.check(GOOD, areas=["orders", "Reports"]), [])
        self.assertEqual(check_summary.check("No visible change: this prepares the reports for a later release."), [])

    def test_length(self):
        at_most = "### A\n\n- " + " ".join(["word"] * 20)
        self.assertEqual(check_summary.check(at_most), [])
        self.broken(at_most + " more", "21 words")
        self.broken("### A\n" + "- One.\n" * 5, "5 bullets")
        self.broken("\n".join(f"### A{n}\n- One." for n in range(13)), "26 lines")

    def test_shape(self):
        self.broken("", "empty")
        self.broken("### A\n\n### B\n- One.", "'A' has no bullet")
        self.broken("- One.", "without an area")
        self.broken("### A\n- One.\nMore about it.", "expected a heading")
        self.broken(GOOD + "\n### Late\n- One.", "is the last line")
        self.broken("### A\n- One.\n\n**What you need to do:**", "asks for nothing")

    def test_technical_words(self):
        for word in ("migration", "Migrations", "branches", "module", "fields", "models", "refactored", "endpoints", "repositories", "commits"):
            with self.subTest(word=word):
                self.broken(f"### A\n- The {word} changed.", "technical word")
        for text in ("The modelling and the fielder.", "A remodel in the afield."):
            self.assertEqual(check_summary.check(f"### A\n- {text}"), [])
        self.assertEqual(check_summary.check("### A\n- Every branch sees its own stock.", allowed=["Branch"]), [])
        self.assertEqual(check_summary.check("### A\n- All branches see their own stock.", allowed=["branches"]), [])
        self.broken("### A\n- All branches use one branch.", "'branch'", allowed=["branches"])

    def test_traces_of_the_code(self):
        for text, what in (("See `total`.", "code"), ("Now on v2.1.", "version"), ("Now on 19.0.1.2.", "version"), ("Now on 1.4.10.", "version"), ("Get version 2.4 now.", "version"),
                           ("Since 4295a35 it works.", "commit id"), ("Fixed in orders.py today.", "file name"),
                           ("[Outcome.]", "placeholder"), ("Fine <!-- note -->", "comment"), ("N/A", "empty answer")):
            with self.subTest(text=text):
                self.broken(f"### A\n- {text}", what)

    def test_ordinary_numbers_and_links_pass(self):
        for text in ("Prices from 12.50 to 1234567 show in full.", "Read [the notice](https://example.com/n).", "Open 24/7 since 2026-12-28.",
                     "Reply by 28.12.2026.", "Reply by 28.12.26.", "Sales reached 1.250.000 in May.", "Read [the notice](https://example.com/n.html) or https://example.com/v2/a.html today.",
                     "We are committed to this."):
            self.assertEqual(check_summary.check(f"### A\n- {text}"), [], text)

    def test_areas_come_from_the_settings(self):
        self.broken(GOOD, "'Reports' is not one of the areas", areas=["Orders"])

    def test_the_command(self):
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            (root / ".claude").mkdir()
            (root / ".claude" / "doc-skills.json").write_text(json.dumps({"areas": ["Orders"]}), encoding="utf-8")
            (root / "deep").mkdir()

            def run(*args, text=GOOD, cwd=root / "deep"):
                return subprocess.run([sys.executable, str(support.SUMMARY / "scripts" / "check_summary.py"), *args],
                                      input=text, capture_output=True, text=True, encoding="utf-8", cwd=cwd)
            r = run("-")
            self.assertEqual((r.returncode, "'Reports'" in r.stdout), (1, True), r.stderr)
            (root / "own.json").write_text("{}", encoding="utf-8")
            self.assertEqual(run("-", "--config", str(root / "own.json")).stdout.strip(), "ok")
            self.assertIn("'₱ → x'", run("-", text="### ₱ → x\n").stdout)
            self.assertEqual(run("missing.md").returncode, 2)
            (root / "own.json").write_text('{"areas": "Orders"}', encoding="utf-8")
            self.assertEqual(run("-", "--config", str(root / "own.json")).returncode, 2)

    def test_the_template_is_only_unfilled(self):
        template = (support.SUMMARY / "assets" / "summary-template.md").read_text(encoding="utf-8")
        self.assertTrue(all("placeholder" in p for p in check_summary.check(template)), check_summary.check(template))


if __name__ == "__main__":
    unittest.main()
