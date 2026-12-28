import argparse
import contextlib
import io
import json
import os
import pathlib
import struct
import tempfile
import time
import unittest
from unittest import mock

import support
import capture
import tunnel

SIGN_IN = {"path": "/login", "user": "#user", "password": "#pass", "submit": "button[type=submit]", "done": "#new",
           "requests": ["POST /api/login"]}


def size(path):
    data = pathlib.Path(path).read_bytes()
    return struct.unpack("!II", data[16:24])


class CaptureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = support.App()
        cls.folder = tempfile.TemporaryDirectory()
        cls.root = pathlib.Path(cls.folder.name)

    @classmethod
    def tearDownClass(cls):
        cls.app.stop()
        cls.folder.cleanup()

    def setUp(self):
        self.app.seen.clear()
        self.app.gets.clear()

    def args(self, guide, *argv):
        path = self.root / "settings.json"
        path.write_text(json.dumps({"guide": {"baseUrl": self.app.base, **guide}}), encoding="utf-8")
        p = argparse.ArgumentParser()
        capture.add_args(p)
        return p.parse_args(["--config", str(path), *argv])

    def refused(self, a, text, **more):
        with self.assertRaises(capture.ERRORS) as e:
            capture.connect(a, **more).close()
        self.assertIn(text, str(e.exception))
        return str(e.exception)

    def test_a_hidden_element_does_not_move_markers_or_measures(self):
        # The banner stands above the button: without it, everything is higher up.
        middle = "(e => e.getBoundingClientRect().y + e.getBoundingClientRect().height / 2)(document.querySelector('{}'))"
        with capture.connect(self.args({"hide": [".banner"]}), out=str(self.root / "hidden")) as b:
            def load():  # every page load starts without the rule that hides
                b.size(1440, 900)
                b.go("/home")
                b.wait("#new")

            with self.subTest("a marker"):
                load()
                shown = b.ev(middle.format("#new"))
                b.mark(1, "#new")
                b.shot("marked")
                self.assertLess(b.ev(middle.format("#new")), shown)
                self.assertAlmostEqual(b.ev(middle.format(".__mk")), b.ev(middle.format("#new")), delta=1)
            with self.subTest("a measure"):
                load()
                measured = b.rect("#new")
                b.shot("measured")
                self.assertEqual(measured, b.rect("#new"))
            with self.subTest("the height"):
                load()
                fitted = b.full_height()
                b.shot("fitted")
                b.size(1440, 900)
                self.assertEqual(fitted, b.full_height())

    def test_shots_markers_and_targets(self):
        out = str(self.root / "shots")
        with capture.connect(self.args({"hide": [".banner"]}), out=out) as b:
            b.go("/home")
            b.wait("#new")
            self.assertEqual(size(b.shot("whole")), (2880, 1800))
            self.assertEqual(b.ev("getComputedStyle(document.querySelector('.banner')).display"), "none")
            r = b.rect("#new")
            plain = pathlib.Path(b.clip("plain", r["x"] - 30, r["y"] - 10, 200, 60)).read_bytes()
            b.mark(1, "#new")
            b.mark(2, "button", text="Archive", where="right")
            self.assertEqual(b.ev("[...document.querySelectorAll('.__mk')].map(e => e.textContent)"), ["1", "2"])
            marked = b.clip("marked", r["x"] - 30, r["y"] - 10, 200, 60)
            self.assertEqual(size(marked), (400, 120))
            self.assertNotEqual(plain, pathlib.Path(marked).read_bytes())
            b.unmark()
            self.assertEqual(b.ev("document.querySelectorAll('.__mk').length"), 0)
            b.click("button", text="New part")
            self.assertEqual(b.ev("state.textContent"), "clicked")
            b.type("#name", "Bolt")
            b.type("#name", "Nut")
            self.assertEqual(b.ev("state.textContent"), "typed Nut")
            self.assertGreater(b.full_height(), 1500)
            for call in (lambda: b.mark(3, "#gone"), lambda: b.click("button", text="Gone")):
                with self.assertRaises(capture.CaptureError):
                    call()
            self.assertIsNone(b.rect("#gone"))

    def test_questions_from_the_page_do_not_stop_it(self):
        with capture.connect(self.args({})) as b:
            b.go("/home")
            self.assertFalse(b.ev("confirm('Delete?')"))
            b.click("#name")
            b.type("#name", "x")
            b.ev("addEventListener('beforeunload', e => { e.preventDefault(); e.returnValue = 'x'; })")
            b.go("/home?again")
            self.assertEqual(b.ev("location.search"), "?again")

    def test_an_address_that_only_changes_its_fragment(self):
        with capture.connect(self.args({})) as b:
            b.go("/home")
            b.go("/home#parts", timeout=5)
            self.assertEqual(b.ev("location.hash"), "#parts")

    def test_what_was_refused_is_reported(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), capture.connect(self.args({"allowRequests": ["POST /write/a"]})) as b:
            b.go("/home")
            b.ev("fetch('/write/a', {method: 'POST'}).then(r => r.status)")
            b.ev("fetch('/write/b?key=1', {method: 'POST'}).catch(() => 0)")
        self.assertEqual(self.app.seen, [("POST", "/write/a")])
        self.assertIn(f"POST {self.app.base}/write/b", err.getvalue())
        self.assertNotIn("key=1", err.getvalue())

    def test_an_allowed_write_may_not_be_redirected_to_another(self):
        with capture.connect(self.args({"allowRequests": ["POST /redirect"]})) as b:
            b.go("/home")
            b.ev("fetch('/redirect', {method: 'POST'}).catch(() => 0)")
        self.assertEqual(self.app.seen, [("POST", "/redirect")])

    def test_the_function_of_the_capture_script_sees_the_body(self):
        with capture.connect(self.args({}), decide=lambda r: json.loads(r.body)["do"] == "read") as b:
            b.go("/home")
            for what in ("read", "write"):
                b.ev("fetch('/write/rpc-%s', {method: 'POST', body: JSON.stringify({do: '%s'})}).catch(() => 0)" % (what, what))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                b.ev("fetch('/write/not-json?pw=s3cret', {method: 'POST', body: 'pw=s3cret'}).catch(() => 0)")
        self.assertEqual(self.app.seen, [("POST", "/write/rpc-read")])
        self.assertIn("/write/not-json: deciding it failed with JSONDecodeError", err.getvalue())
        self.assertNotIn("s3cret", err.getvalue())

    def test_signs_in(self):
        a = self.args({"signIn": SIGN_IN}, "--user", "ana", "--password-env", "GUIDE_TEST_PW")
        with mock.patch.dict(os.environ, GUIDE_TEST_PW="s3cret-pass"), capture.connect(a) as b:
            self.assertEqual(b.ev("location.pathname"), "/home")
            b.ev("fetch('/api/login', {method: 'POST', body: '{}'}).catch(() => 0)")
        self.assertEqual(self.app.seen, [("POST", "/api/login")])

    def test_a_failed_sign_in_says_why_and_keeps_the_password(self):
        wait = capture.Browser.wait
        with mock.patch.object(capture.Browser, "wait", lambda s, sel, text=None, timeout=60: wait(s, sel, text, min(timeout, 2))), \
                mock.patch.dict(os.environ, GUIDE_TEST_PW="wr0ng-pass"):
            a = self.args({"signIn": SIGN_IN}, "--user", "ana", "--password-env", "GUIDE_TEST_PW")
            self.assertNotIn("wr0ng-pass", self.refused(a, "sign-in as 'ana' did not finish"))
            a = self.args({"signIn": {**SIGN_IN, "requests": []}}, "--user", "ana", "--password-env", "GUIDE_TEST_PW")
            self.refused(a, f"Requests refused: POST {self.app.base}/api/login")

    def test_the_password_comes_from_the_environment_only(self):
        self.refused(self.args({"signIn": SIGN_IN}, "--user", "ana"), "--password-env")
        self.refused(self.args({"signIn": SIGN_IN}, "--user", "ana", "--password-env", "GUIDE_NOT_SET"), "is not set")
        self.refused(self.args({}, "--user", "ana", "--password-env", "GUIDE_NOT_SET"), "guide.signIn")

    def test_no_sign_in_without_the_proof(self):
        # The proof is usually the banner that the pictures leave out.
        proof = {"signIn": SIGN_IN, "testCopyProof": {"path": "/login", "text": "TEST COPY"}, "hide": ["#copy"]}
        user = ("--user", "ana", "--password-env", "GUIDE_TEST_PW")
        with mock.patch.dict(os.environ, GUIDE_TEST_PW="s3cret-pass"):
            capture.connect(self.args(proof, *user)).close()
            self.assertEqual(self.app.seen, [("POST", "/api/login")])
            self.app.seen.clear()
            proof["testCopyProof"]["text"] = "NOT THERE"
            with mock.patch.object(capture, "PROOF_SECONDS", 1):
                self.refused(self.args(proof, *user), "does not contain 'NOT THERE'")
        self.assertEqual(self.app.seen, [])

    def test_a_page_that_leads_to_another_machine(self):
        def here(host, port, connect=tunnel._connect):
            return connect("127.0.0.1" if host == "app.example.com" else host, port)
        with mock.patch.object(tunnel, "_connect", here):
            with capture.connect(self.args({})) as b:
                with self.assertRaisesRegex(capture.CaptureError, "leads to another machine: GET http://app.example.com"):
                    b.go("/away")
                b.go("/home")
                self.assertIsNone(b._away)
                b.ev("location.href = '/away'")
                deadline = time.monotonic() + 20
                while not b._away and time.monotonic() < deadline:
                    b.sleep(0.05)
                self.assertIn("app.example.com", b._away or "nothing was refused")
            self.assertNotIn("/landed", self.app.gets)
            with capture.connect(self.args({}, "--allow-remote")) as b:
                b.go("/away")
                self.assertEqual(b.ev("location.pathname"), "/landed")

    def test_a_form_at_another_address_does_not_get_the_password(self):
        a = self.args({"signIn": {**SIGN_IN, "path": "/other-login"}}, "--user", "ana", "--password-env", "GUIDE_TEST_PW")
        with mock.patch.dict(os.environ, GUIDE_TEST_PW="s3cret-pass"):
            self.refused(a, f"/other-login leads to {self.app.other}")
        self.assertEqual(self.app.seen, [])

    def test_a_page_may_read_from_another_address(self):
        with capture.connect(self.args({})) as b:
            b.go("/home")
            self.assertEqual(b.ev(f"fetch('{self.app.other}/home').then(r => r.status)"), 200)

    def test_a_file_in_a_request_is_not_taken_for_an_empty_body(self):
        upload = self.root / "upload.txt"
        upload.write_text("mutation", encoding="utf-8")
        entry = {"request": "POST /write/upload", "body": "^(?!.*mutation)"}
        with capture.connect(self.args({"allowRequests": [entry]})) as b:
            b.go("/home")
            b.ev("document.body.append(Object.assign(document.createElement('input'), {type: 'file', id: 'file'}))")
            node = b.page.send("Runtime.evaluate", {"expression": "document.querySelector('#file')"})["result"]["objectId"]
            b.page.send("DOM.setFileInputFiles", {"files": [str(upload)], "objectId": node})
            for body in ("file.files[0]", "new Blob(['mutation'])", "new Uint8Array([31, 139, 8, 255])"):
                b.ev("fetch('/write/upload', {method: 'POST', body: %s}).catch(() => 0)" % body)
            self.assertEqual(self.app.seen, [])
            b.ev("fetch('/write/upload', {method: 'POST', body: 'query'}).catch(() => 0)")
        self.assertEqual(self.app.seen, [("POST", "/write/upload")])

    def test_what_counts_as_a_body(self):
        part = {"bytes": "YWI="}
        for sent, body in (({}, ""), ({"hasPostData": True}, None), ({"postDataEntries": [part, part]}, "abab"),
                           ({"postDataEntries": [part, {}], "postData": "ab"}, None), ({"postDataEntries": [{"bytes": "H4sI/w=="}]}, None)):
            self.assertEqual(capture.body_of(sent), body, sent)

    def test_the_settings_in_use_are_named(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(capture.CaptureError):
            capture.connect(self.args({"baseUrl": ""}))
        self.assertIn(f"settings: {self.root / 'settings.json'}", err.getvalue())

    def test_another_machine_is_refused(self):
        self.refused(self.args({"baseUrl": "https://app.example.com"}), "not on this machine")
        self.refused(self.args({"baseUrl": ""}), "no address")

    def test_output_inside_a_repository_is_refused(self):
        self.refused(self.args({}), "refusing --out", out=str(support.ROOT / "tests" / "shots"))
        self.assertEqual(self.app.gets, [])


if __name__ == "__main__":
    unittest.main()
