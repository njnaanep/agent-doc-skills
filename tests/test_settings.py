import json
import pathlib
import tempfile
import unittest

import support  # noqa: F401
import settings


class SettingsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)

    def write(self, data, where="s.json"):
        path = self.root / where
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return str(path)

    def refused(self, data, text):
        with self.assertRaises(settings.SettingsError) as e:
            settings.load(self.write(data))
        self.assertIn(text, str(e.exception))

    def test_finds_the_file_of_the_nearest_folder_above(self):
        path = self.write({}, ".claude/doc-skills.json")
        deep = self.root / "a" / "b"
        deep.mkdir(parents=True)
        self.assertEqual(settings.find(deep), path)

    def test_a_named_file_must_exist(self):
        with self.assertRaises(settings.SettingsError):
            settings.load(str(self.root / "missing.json"))

    def test_a_full_file_loads(self):
        data = {"product": "P", "areas": ["Stock"], "allowedWords": ["model"], "guide": {
            "baseUrl": "http://localhost:1", "paper": "a4", "allowSockets": True, "hide": [".x"],
            "signIn": {"path": "/in", "user": "#u", "password": "#p", "submit": "b", "done": "nav", "requests": ["POST /in"]},
            "testCopyProof": {"path": "/", "text": "COPY"},
            "allowRequests": ["POST /a/*", {"request": "POST /graphql", "body": "^query"}],
            "refuseRequests": ["GET /logout"]}}
        self.assertEqual(settings.load(self.write(data)), data)

    def test_mistakes_are_named(self):
        self.refused("{", "not valid JSON")
        self.refused([], "expected an object")
        self.refused({"guide": {"refuseRequest": []}}, "'refuseRequest'")
        self.refused({"guide": {"allowSockets": "yes"}}, "expected bool")
        self.refused({"guide": {"paper": "a5"}}, "guide.paper")
        self.refused({"guide": {"signIn": {"path": "/in"}}}, "'user' is missing")
        self.refused({"guide": {"testCopyProof": {"path": "/", "text": ""}}}, "'text' is missing")
        self.refused({"areas": [""]}, "areas")

    def test_a_request_needs_a_method_and_an_address(self):
        for entry in ("/items", "POST items", "* /items", "post /items", "POST http://*/x", 3):
            with self.subTest(entry=entry):
                self.refused({"guide": {"allowRequests": [entry]}}, "guide.allowRequests")
        self.refused({"guide": {"allowRequests": [{"request": "POST /a", "body": "("}]}}, "regular expression")
        self.refused({"guide": {"allowRequests": [{"request": "POST /a"}]}}, "'body' is missing")


if __name__ == "__main__":
    unittest.main()
