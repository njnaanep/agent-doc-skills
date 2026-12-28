"""What keeps the skills independent and the repository honest."""

import ast
import json
import re
import subprocess
import sys
import unittest

import support
import settings

SKILLS = support.ROOT / "skills"
# One name on a line. Git ignores the file, so it is only on the machines of those who may know them.
PRIVATE_NAMES = support.ROOT / "tests" / "private-names.txt"
# Products, frameworks, and paths of one machine. The tools a skill itself
# uses (a Chromium browser, Python, git) are not on the list.
BANNED = re.compile(
    r"\b(?:Odoo|React|Angular|Vue|Svelte|Vite|Next\.js|jQuery|Django|Flask|Rails|Laravel|Spring Boot|"
    r"ASP\.NET|Blazor|WordPress|Postgres(?:QL)?|MySQL|Playwright|Selenium|GitHub|GitLab|Bitbucket)\b|\.NET\b|\b[A-Z]:[\\/]", re.I)


def files(folder):
    return [p for p in sorted(folder.rglob("*")) if p.is_file() and "vendor" not in p.parts and "__pycache__" not in p.parts]


def private_names(text):
    """A pattern for the names in the text, or None when it holds none."""
    names = [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")]
    return re.compile("|".join(map(re.escape, names)), re.I) if names else None


class RepositoryTest(unittest.TestCase):
    def test_no_skill_names_a_product_or_a_framework(self):
        for path in files(SKILLS):
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                found = BANNED.search(line)
                self.assertIsNone(found, f"{path.relative_to(support.ROOT)}:{n}: {found and found[0]!r}")

    def test_the_list_finds_what_it_should(self):
        for text in ("an Odoo view", "ASP.NET Core", "a .NET API", r"C:\Users", "D:/x", "react hooks"):
            self.assertRegex(text, BANNED)
        for text in ("reaction", "http://localhost", "the phone", "a: /b"):
            self.assertNotRegex(text, BANNED)

    @unittest.skipUnless(PRIVATE_NAMES.exists(), "no list of private names on this machine")
    def test_no_file_holds_a_private_name(self):
        banned = private_names(PRIVATE_NAMES.read_text(encoding="utf-8-sig"))
        self.assertIsNotNone(banned, "the list of private names is empty")
        # New files that are not staged yet count as well; ignored ones do not.
        listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                                cwd=support.ROOT, capture_output=True, check=True).stdout.decode("utf-8")
        names = [n for n in listed.split("\0") if n and (support.ROOT / n).is_file()]
        self.assertIn("README.md", names)
        self.assertNotIn("tests/private-names.txt", names)
        # A failure must not print the name: its output may end up in a pull request.
        for name in names:
            self.assertFalse(bool(banned.search(name)), "the name of a file holds a private name")
            text = (support.ROOT / name).read_text(encoding="utf-8", errors="replace")
            for n, line in enumerate(text.splitlines(), 1):
                self.assertFalse(bool(banned.search(line)), f"{name}:{n} holds a private name")

    def test_the_private_names_are_read_from_lines(self):
        names = private_names("# a note\n\nAcme\n  Two Words \n")
        for text in ("at acme.example", "ACMESHOP", "two words"):
            self.assertRegex(text, names)
        self.assertNotRegex("a note", names)
        self.assertIsNone(private_names("# a note\n\n"))

    def test_each_skill_holds_the_licence(self):
        licence = (support.ROOT / "LICENSE").read_text(encoding="utf-8")
        for skill in SKILLS.iterdir():
            self.assertEqual((skill / "LICENSE").read_text(encoding="utf-8"), licence, skill.name)

    def test_the_marketplace_offers_this_plugin(self):
        folder = support.ROOT / ".claude-plugin"
        plugin = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
        entries = json.loads((folder / "marketplace.json").read_text(encoding="utf-8"))["plugins"]
        self.assertEqual([(e["name"], e["source"]) for e in entries], [(plugin["name"], "./")])
        self.assertNotIn("version", entries[0], "plugin.json holds the version")

    def test_scripts_import_only_the_standard_library_and_each_other(self):
        for skill in SKILLS.iterdir():
            own = {p.stem for p in skill.rglob("*.py")}
            for path in skill.rglob("*.py"):
                for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                    names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                        [node.module] if isinstance(node, ast.ImportFrom) else []
                    for name in names:
                        self.assertIn(name.split(".")[0], own | set(sys.stdlib_module_names), str(path))

    def test_each_skill_is_named_as_its_folder(self):
        for skill in SKILLS.iterdir():
            head = (skill / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
            self.assertIn(f"\nname: {skill.name}\n", head)
            self.assertLess(len(re.search(r"^description: (.+)$", head, re.M)[1]), 1024)

    def test_files_that_the_documents_name_exist(self):
        for skill in SKILLS.iterdir():
            for path in skill.rglob("*.md"):
                if "vendor" in path.parts:
                    continue
                for name in re.findall(r"\b((?:scripts|assets|reference|examples)/[\w./-]*\w)", path.read_text(encoding="utf-8")):
                    self.assertTrue((skill / name).exists(), f"{path.name} names {name}")
        for path in [support.ROOT / "README.md", support.ROOT / "CLAUDE.md", *(support.ROOT / "Documentation").rglob("*.md")]:
            for link in re.findall(r"\]\((?!https?:|#)([^)#]+)", path.read_text(encoding="utf-8")):
                self.assertTrue((path.parent / link).exists(), f"{path.name} links to {link}")

    def test_the_example_settings_are_valid(self):
        self.assertTrue(settings.load(str(support.GUIDE / "examples" / "doc-skills.json")))

    def test_every_settings_key_is_documented(self):
        text = (support.GUIDE / "reference" / "settings.md").read_text(encoding="utf-8")
        for key in (*settings.TOP, *settings.GUIDE, *settings.SIGN_IN):
            self.assertIn(f"`{key}`", text)

    def test_the_git_hooks_can_run(self):
        # Git skips a hook that is not executable, except on Windows, where the mark is easily lost.
        listed = subprocess.run(["git", "ls-files", "-s", ".githooks"], cwd=support.ROOT, capture_output=True, text=True).stdout
        self.assertEqual([line for line in listed.splitlines() if not line.startswith("100755")], [])

    def test_the_version_heads_the_changelog(self):
        plugin = json.loads((support.ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        changelog = (support.ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual(re.search(r"^## (\S+)", changelog, re.M)[1], plugin["version"])

    def test_claude_md_stays_short(self):
        limit = json.loads((support.ROOT / ".claude" / "hooks" / "guard.config.json").read_text(encoding="utf-8"))["claudeMdLineLimit"]
        self.assertLess(len((support.ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()), limit)


if __name__ == "__main__":
    unittest.main()
