import unittest

import support  # noqa: F401
from rules import Request, Rules, is_local

BASE = "http://localhost:5000"


def allows(method, address, body="", headers=None, signing_in=False, **rules):
    r = Rules(BASE, **rules)
    r.signing_in = signing_in
    return r.allows(Request(method, address if address.startswith("http") else BASE + address, body, headers or {}))


class RulesTest(unittest.TestCase):
    def test_reads_pass_and_writes_do_not(self):
        for method in ("GET", "HEAD", "OPTIONS"):
            self.assertTrue(allows(method, "/items"), method)
        for method in ("POST", "PUT", "PATCH", "DELETE", "PROPFIND"):
            self.assertFalse(allows(method, "/items"), method)

    def test_a_read_that_asks_to_be_treated_as_a_write_does_not_pass(self):
        self.assertFalse(allows("GET", "/items/1", headers={"X-HTTP-Method-Override": "DELETE"}))

    def test_an_entry_does_not_allow_a_method_in_a_header(self):
        rule = {"headers": {"x-http-method-override": "DELETE"}, "allow": ["POST /items"], "sign_in": ["POST /items"], "signing_in": True}
        self.assertFalse(allows("POST", "/items", **rule))
        self.assertTrue(allows("POST", "/items", decide=lambda r: r.headers["x-http-method-override"] == "DELETE", **rule))

    def test_a_body_that_cannot_be_read_is_not_an_empty_one(self):
        self.assertFalse(allows("POST", "/a", None, allow=[{"request": "POST /a", "body": "^(?!.*mutation)"}]))
        self.assertFalse(allows("POST", "/a", None, decide=lambda r: True))
        self.assertTrue(allows("POST", "/a", None, allow=["POST /a"]))

    def test_an_address_below_a_folder(self):
        def under(address, **rules):
            return Rules("http://localhost:5000/shop", **rules).allows(Request("GET" if "refuse" in rules else "POST", BASE + address))
        self.assertFalse(under("/shop/logout", refuse=["GET /logout"]))
        self.assertTrue(under("/shop/search", allow=["POST /search"]))
        self.assertFalse(under("/search", allow=["POST /search"]))

    def test_an_address_inside_the_query(self):
        self.assertFalse(allows("GET", "/logout?next=http://x/y", refuse=["GET /logout?next=http://x/y"]))

    def test_the_page_stays_on_this_machine(self):
        page = Request("GET", "https://app.example.com/", page=True)
        self.assertFalse(Rules(BASE).allows(page))
        self.assertTrue(Rules(BASE, allow_remote=True).allows(page))
        self.assertTrue(allows("GET", "https://fonts.example.com/a.woff2"))

    def test_an_entry_allows_its_method_and_address_only(self):
        rule = {"allow": ["POST /items/*/search"]}
        self.assertTrue(allows("POST", "/items/7/search", **rule))
        for method, address in (("PUT", "/items/7/search"), ("POST", "/items/7/8/search"), ("POST", "/items/7/search/x"),
                                ("POST", "/x/items/7/search"), ("POST", "http://localhost:5001/items/7/search")):
            self.assertFalse(allows(method, address, **rule), (method, address))

    def test_two_stars_cross_slashes(self):
        self.assertTrue(allows("POST", "/a/b/c", allow=["POST /a/**"]))

    def test_a_query_must_be_named(self):
        self.assertFalse(allows("POST", "/rpc?do=delete", allow=["POST /rpc"]))
        self.assertFalse(allows("POST", "/rpc?do=delete", allow=["POST /**"]))
        self.assertTrue(allows("POST", "/rpc?do=list", allow=["POST /rpc?do=list"]))
        self.assertFalse(allows("POST", "/rpc?do=delete", allow=["POST /rpc?do=list"]))

    def test_an_entry_may_name_another_server(self):
        rule = {"allow": ["POST http://localhost:5001/token"]}
        self.assertTrue(allows("POST", "http://localhost:5001/token", **rule))
        self.assertFalse(allows("POST", "/token", **rule))

    def test_a_body_pattern_must_match(self):
        rule = {"allow": [{"request": "POST /graphql", "body": r"^(?!.*\bmutation\b)"}]}
        self.assertTrue(allows("POST", "/graphql", '{"query":"query {\n items }"}', **rule))
        self.assertFalse(allows("POST", "/graphql", '{"query":"query {\n x }\n mutation { drop }"}', **rule))

    def test_a_refusal_wins_over_everything(self):
        rule = {"refuse": ["GET /logout", "POST /a/b"], "allow": ["POST /a/*"], "decide": lambda r: True}
        self.assertFalse(allows("GET", "/logout", **rule))
        self.assertFalse(allows("GET", "/logout?next=/", **rule))
        self.assertFalse(allows("GET", "/logout/", **rule))
        self.assertTrue(allows("GET", "/tasks", refuse=["GET /tasks/*"]))
        for address in ("/tasks/7", "/tasks/7/", "/tasks/7?x", "/tasks/7/?x"):
            self.assertFalse(allows("GET", address, refuse=["GET /tasks/*"]), address)
        self.assertFalse(allows("POST", "/a/b", **rule))
        self.assertTrue(allows("POST", "/a/c", **rule))

    def test_sign_in_requests_pass_during_the_sign_in_only(self):
        rule = {"sign_in": ["POST /in"]}
        self.assertTrue(allows("POST", "/in", signing_in=True, **rule))
        self.assertFalse(allows("POST", "/in", **rule))
        self.assertFalse(allows("POST", "/items", signing_in=True, **rule))

    def test_the_function_must_say_true(self):
        self.assertTrue(allows("POST", "/rpc", "read", decide=lambda r: r.body == "read" and r.path == "/rpc"))
        self.assertFalse(allows("POST", "/rpc", "write", decide=lambda r: r.body == "read"))
        self.assertFalse(allows("POST", "/rpc", decide=lambda r: "yes"))

    def test_no_write_leaves_this_machine_without_leave(self):
        rule = {"allow": ["POST https://api.example.com/x"], "decide": lambda r: True}
        self.assertFalse(allows("POST", "https://api.example.com/x", **rule))
        self.assertTrue(allows("POST", "https://api.example.com/x", allow_remote=True, **rule))

    def test_what_counts_as_this_machine(self):
        for host in ("localhost", "LOCALHOST", "app.localhost", "127.0.0.1", "127.9.9.9", "[::1]"):
            self.assertTrue(is_local(f"http://{host}:80/"), host)
        for host in ("example.com", "localhost.example.com", "192.168.1.4", "10.0.0.1", "0.0.0.0", "host.docker.internal"):
            self.assertFalse(is_local(f"http://{host}:80/"), host)


if __name__ == "__main__":
    unittest.main()
