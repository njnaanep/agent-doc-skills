"""Decides which requests a capture may send. Everything that could write is refused unless the
project's settings, or a function from its capture script, allow that one request."""

import dataclasses
import ipaddress
import re
from urllib.parse import urlsplit

import settings

READS = ("GET", "HEAD", "OPTIONS")
# Frameworks let a request of one method act as another through these. A read that carries one is
# not a read.
OVERRIDES = ("x-http-method-override", "x-http-method", "x-method-override")


@dataclasses.dataclass(frozen=True)
class Request:
    method: str
    url: str
    body: str | None = ""  # None when there is one that could not be read as text
    headers: dict = dataclasses.field(default_factory=dict)
    page: bool = False  # it loads the page that is captured

    @property
    def path(self):
        return urlsplit(self.url).path


def is_local(url):
    """True for an address on this machine."""
    host = (urlsplit(url).hostname or "").rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def origin(url):
    u = urlsplit(url)
    port = u.port or {"http": 80, "https": 443}.get(u.scheme)
    return u.scheme, (u.hostname or "").lower(), port


class Pattern:
    """One settings entry. In the address, * is any run of characters without a slash and ** any
    run at all. An entry without a ? matches only an address without a query, so that a write
    named in the query is not let through by its path."""

    def __init__(self, entry, base):
        self.method, address, self.body = settings.parse_request(entry)
        # settings.parse_request made sure that there is a slash after the host.
        full = address if address.startswith(("http://", "https://")) else base.rstrip("/") + address
        self.origin = origin(full)
        rest = full.split("://", 1)[1]
        rest = rest[rest.index("/"):]
        self.ends_open = rest.endswith("*")
        parts = re.split(r"(\*\*|\*)", rest)
        self.rest = re.compile("".join({"*": "[^/?]*", "**": ".*"}.get(p, re.escape(p)) for p in parts), re.S)

    def matches(self, request):
        u = urlsplit(request.url)
        rest = (u.path or "/") + (f"?{u.query}" if u.query else "")
        if "?" in rest and r"\?" not in self.rest.pattern:
            return False
        return (request.method == self.method and origin(request.url) == self.origin
                and self.rest.fullmatch(rest) is not None
                and (self.body is None or (request.body is not None and self.body.search(request.body) is not None)))


class Rules:
    """allows(request) is the one decision. `signing_in` widens it for the sign-in only.

    `decide` is the capture script's own function, for a system that reads through POST and tells
    a read from a write by the body. It gets every request the settings leave refused, and
    allows one by returning True.
    """

    def __init__(self, base, allow=(), refuse=(), sign_in=(), decide=None, allow_remote=False):
        self.allow = [Pattern(e, base) for e in allow]
        self.refuse = [Pattern(e, base) for e in refuse]
        self.sign_in = [Pattern(e, base) for e in sign_in]
        self.decide = decide
        self.allow_remote = allow_remote
        self.signing_in = False

    def allows(self, request):
        # A refusal ignores the query unless it names one, and a slash at the end: it should catch
        # more, not less.
        bare = request.url.split("?")[0].split("#")[0]
        same = [request, *(dataclasses.replace(request, url=u) for u in (bare, bare.rstrip("/")))]
        with_slash = dataclasses.replace(request, url=bare.rstrip("/") + "/")
        for p in self.refuse:
            # A slash is not added for "/tasks/*": that is about what is below /tasks/, not about /tasks.
            if any(p.matches(r) for r in same) or (not p.ends_open and p.matches(with_slash)):
                return False
        # The page itself may not leave this machine. The fonts and pictures it loads may.
        if request.page and not is_local(request.url) and not self.allow_remote:
            return False
        overridden = any(h.lower() in OVERRIDES for h in request.headers)
        if request.method in READS and not overridden:
            return True
        # A page on this machine may still talk to a server elsewhere.
        if not is_local(request.url) and not self.allow_remote:
            return False
        # The settings name a method, and the server would act on another one.
        if not overridden and any(p.matches(request) for p in self.allow):
            return True
        if not overridden and self.signing_in and any(p.matches(request) for p in self.sign_in):
            return True
        return self.decide is not None and request.body is not None and self.decide(request) is True
