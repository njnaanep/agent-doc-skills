"""Build the general-user PDF from a guide written on assets/guide-template.html.

    python build_pdf.py guide.html --out <dir> [--name "App - Click Path Guide"] [--browser PATH]

Puts assets/base-style.css in place of <!--STYLE-->, inlines every relative <img src> as base64,
and writes <name>.html (self-contained) and <name>.pdf to --out. The margins come from the
stylesheet's @page rule, the page size from --paper.
"""

import argparse
import base64
import html
import os
import re
import sys
import urllib.parse

import cdp
import guard_out
import settings

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
        ".webp": "image/webp", ".svg": "image/svg+xml"}
PRINT = {
    "printBackground": True,
    "preferCSSPageSize": True,
    "displayHeaderFooter": False,
    "generateTaggedPDF": True,
    "generateDocumentOutline": True,
}


class BuildError(Exception):
    pass


def inline_images(page, src_dir):
    """A missing image is an error: a silently dropped figure looks like a guide that never had one."""
    def repl(m):
        src = m.group(2)
        if re.match(r"(data|https?|file):", src):
            return m.group(0)
        path = os.path.join(src_dir, html.unescape(src))
        if not os.path.isfile(path):  # markdown writes a space or an accent as %20
            path = os.path.join(src_dir, urllib.parse.unquote(html.unescape(src)))
        if not os.path.isfile(path):
            raise BuildError(f"image not found: {path} (referenced as {src!r})")
        mime = MIME.get(os.path.splitext(path)[1].lower())
        if not mime:
            raise BuildError(f"unsupported image type: {src}")
        with open(path, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        return f"{m.group(1)}data:{mime};base64,{data}{m.group(3)}"

    return re.sub(r'(<img\b[^>]*?\bsrc=")([^"]+)(")', repl, page)


def paper_of(a):
    return a.paper or settings.load(a.config).get("guide", {}).get("paper", "letter")


def assemble(src, paper="letter"):
    with open(src, encoding="utf-8") as f:
        page = f.read()
    if "<!--STYLE-->" not in page:
        raise BuildError(f"{src} has no <!--STYLE--> placeholder; start from assets/guide-template.html")
    with open(os.path.join(ASSETS, "base-style.css"), encoding="utf-8") as f:
        style = f.read().replace("size: Letter;", f"size: {'A4' if paper == 'a4' else 'Letter'};", 1)
    page = page.replace("<!--STYLE-->", f"<style>\n{style}</style>", 1)
    return inline_images(page, os.path.dirname(os.path.abspath(src)))


def title_of(page):
    m = re.search(r"<title>(.*?)</title>", page, re.S)
    return html.unescape(m.group(1)).strip() if m else "Guide"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("src", help="the guide's HTML, with its images beside it")
    p.add_argument("--out", required=True, help="directory for the built HTML and PDF")
    p.add_argument("--name", help='file name without extension (default: "<title> - Click Path Guide")')
    p.add_argument("--paper", choices=sorted(cdp.PAPER_SIZES),
                   help="page size (default: guide.paper in the settings, else letter)")
    p.add_argument("--config", metavar="PATH", help="the settings file (default: the nearest .claude/doc-skills.json)")
    cdp.add_browser_arg(p)
    a = p.parse_args()
    try:
        guard_out.check(a.out)
        page = assemble(a.src, paper_of(a))
        left = sorted(set(re.findall(r"\[[A-Z][^\]<>]{0,120}\]", re.sub(r"<!--.*?-->", "", page, flags=re.S))))
        if left:
            print(f"warning: template placeholders left: {', '.join(left)}", file=sys.stderr)
        name = re.sub(r'[<>:"/\\|?*]', "-", a.name or f"{title_of(page)} - Click Path Guide")
        os.makedirs(a.out, exist_ok=True)
        html_out = os.path.join(a.out, f"{name}.html")
        pdf_out = os.path.join(a.out, f"{name}.pdf")
        if os.path.abspath(html_out) == os.path.abspath(a.src):
            raise BuildError(f"the built HTML would overwrite its source {a.src}; pass --name or another --out")
        with open(html_out, "w", encoding="utf-8") as f:
            f.write(page)
        with cdp.launch(a.browser) as b:
            data = cdp.print_to_pdf(b.page, html_out, PRINT)
        with open(pdf_out, "wb") as f:
            f.write(data)
    except (BuildError, guard_out.GuardError, settings.SettingsError, cdp.BrowserError, cdp.CDPError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"{len(data) // 1024} KB, {cdp.pdf_pages(data)} pages: {pdf_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
