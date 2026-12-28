"""One write through every channel a page has, with the guard or without it. The run without it
is what makes the other mean something: it shows that the write does arrive when nothing stops it."""

import concurrent.futures
import time

import support
import capture
import cdp
import rules


def reaches(expression, guarded, sockets=False):
    """What reached the server, and whether the page is known to have tried."""
    app = support.App()
    try:
        if guarded:
            with capture.Browser(app.base, rules.Rules(app.base), sockets=sockets) as b:
                b.go("/home")
                b.ev(expression)
                # Waiting for the failure, not for a fixed time: on a busy machine a write that is
                # only late would look like one that was stopped.
                def failed():
                    if "window.tried" in expression:
                        return b.ev("window.tried === true")
                    return any("/write/" in r for r in b.refused)
                deadline = time.monotonic() + 25
                while not (app.seen or failed()) and time.monotonic() < deadline:
                    time.sleep(0.1)
                time.sleep(0.3)
                tried = failed()
        else:
            tried = True
            with cdp.launch() as process:
                page = process.page
                page.send("Page.enable")
                loaded = page.once("Page.loadEventFired")
                page.send("Page.navigate", {"url": app.base + "/home"})
                loaded.wait(20)
                page.send("Runtime.evaluate", {"expression": expression, "userGesture": True})
                deadline = time.monotonic() + 15
                while not app.seen and time.monotonic() < deadline:
                    time.sleep(0.1)
        return list(app.seen), tried
    finally:
        app.stop()


def each(guarded):
    """(channel, what reached the server, whether it was tried) for every channel. The two test files
    that use this may run side by side, so each keeps to two browsers at a time."""
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        jobs = {name: pool.submit(reaches, e, guarded) for name, e in support.CHANNELS.items()}
    return [(name, *job.result()) for name, job in jobs.items()]
