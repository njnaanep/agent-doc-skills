"""Render PDF pages to PNG so they can be looked at, with pdf.js running inside the headless browser.

    python look.py guide.pdf [--out DIR] [--pages 1-3,5] [--scale 1.5]

Writes page-01.png, page-02.png, ... to --out (default: <pdf name>-pages beside the PDF) and
prints their paths. A PDF nobody has looked at is not finished: view every page.
"""

import argparse
import base64
import json
import os
import pathlib
import sys

import cdp
import guard_out
import settings  # noqa: F401  (sets the output's encoding)

VENDOR = pathlib.Path(__file__).resolve().parent.parent / "assets" / "vendor"


def parse_pages(spec, count):
    if not spec:
        return list(range(1, count + 1))
    pages = []
    for part in spec.split(","):
        lo, _, hi = part.strip().partition("-")
        pages.extend(range(int(lo), int(hi or lo) + 1))
    bad = [n for n in pages if not 1 <= n <= count]
    if bad:
        raise ValueError(f"--pages {spec}: the PDF has {count} pages")
    return pages


def ev(page, expr, timeout=120):
    r = page.send("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True}, timeout)
    if r.get("exceptionDetails"):
        d = r["exceptionDetails"]
        raise cdp.CDPError((d.get("exception") or {}).get("description") or d.get("text"))
    return r["result"].get("value")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pdf")
    p.add_argument("--out", help="directory for the PNGs (default: <pdf name>-pages beside the PDF)")
    p.add_argument("--pages", help="pages to render, e.g. 1-3,5 (default: all)")
    p.add_argument("--scale", type=float, default=1.5, help="1.0 is 72 dpi (default 1.5)")
    cdp.add_browser_arg(p)
    a = p.parse_args()
    out = a.out or os.path.splitext(a.pdf)[0] + "-pages"
    try:
        guard_out.check(out)
        with open(a.pdf, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        # A file:// page may import file:// modules only with this flag; without it the import of
        # the vendored pdf.js is refused.
        with cdp.launch(a.browser, args=["--allow-file-access-from-files"]) as b:
            blank = pathlib.Path(b.profile) / "look.html"
            blank.write_text("<!doctype html><title>look</title>", encoding="utf-8")
            b.page.send("Page.enable")
            loaded = b.page.once("Page.loadEventFired")
            b.page.send("Page.navigate", {"url": blank.as_uri()})
            loaded.wait(30)
            count = ev(b.page, f"""(async () => {{
                const pdfjs = await import({json.dumps((VENDOR / 'pdf.min.mjs').as_uri())});
                pdfjs.GlobalWorkerOptions.workerSrc = {json.dumps((VENDOR / 'pdf.worker.min.mjs').as_uri())};
                const bytes = Uint8Array.from(atob({json.dumps(data)}), c => c.charCodeAt(0));
                window.__doc = await pdfjs.getDocument({{data: bytes}}).promise;
                return window.__doc.numPages;
            }})()""")
            os.makedirs(out, exist_ok=True)
            for n in parse_pages(a.pages, count):
                url = ev(b.page, f"""(async () => {{
                    const pg = await window.__doc.getPage({n});
                    const v = pg.getViewport({{scale: {a.scale}}});
                    const c = document.createElement('canvas');
                    c.width = Math.ceil(v.width); c.height = Math.ceil(v.height);
                    const ctx = c.getContext('2d');
                    ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, c.width, c.height);
                    await pg.render({{canvasContext: ctx, viewport: v}}).promise;
                    return c.toDataURL('image/png');
                }})()""")
                path = os.path.join(out, f"page-{n:02}.png")
                with open(path, "wb") as f:
                    f.write(base64.b64decode(url.split(",", 1)[1]))
                print(path)
    except (ValueError, guard_out.GuardError, cdp.BrowserError, cdp.CDPError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"{count} pages in the PDF")
    return 0


if __name__ == "__main__":
    sys.exit(main())
