"""Build the technical-reader PDF from a markdown guide and the images beside it.

    python build_md.py guide.md --out <dir> [--name NAME] [--browser PATH]

markdown-it runs inside the browser page. Writes <name>.pdf to --out, with the document title and
the page count in the footer. NAME defaults to the markdown file's name. The markdown and its
images are the technical reader's copy; the intermediate HTML stays in the browser's temporary
profile, so it can never overwrite a guide.html beside the markdown.

An image alone on its line becomes a figure captioned with its alt text. Relative links to other
.md files keep their words and lose the link, which would be dead in a PDF. "- [ ]" items print
as checkboxes.
"""

import argparse
import html
import json
import os
import re
import sys

import build_pdf
import cdp
import guard_out
import settings

ASSETS = build_pdf.ASSETS


def render(page, src):
    with open(os.path.join(ASSETS, "vendor", "markdown-it.min.js"), encoding="utf-8") as f:
        lib = f.read()
    expr = (f"{lib}\n;markdownit({{html: true, linkify: false, typographer: false}})"
            f".render({json.dumps(src)})")
    r = page.send("Runtime.evaluate", {"expression": expr, "returnByValue": True})
    if r.get("exceptionDetails"):
        raise build_pdf.BuildError(f"markdown-it failed: {r['exceptionDetails'].get('text')}")
    return r["result"]["value"]


def slug(inner):
    text = re.sub(r"<[^>]+>", "", inner).lower()
    text = re.sub(r"[^\w\s-]", "", text, flags=re.ASCII).strip()
    return re.sub(r"\s+", "-", text)


def transform(body):
    # markdown-it emits no heading ids; a contents list linking to #section needs them.
    body = re.sub(r"<h([123])>(.*?)</h\1>", lambda m: f'<h{m[1]} id="{slug(m[2])}">{m[2]}</h{m[1]}>', body, flags=re.S)
    body = re.sub(r'<a href="(?!https?:)[^"]*\.md(?:#[^"]*)?">(.*?)</a>', r"\1", body, flags=re.S)
    body = re.sub(r"<li>\s*\[ \]\s*", '<li class="task">', body)
    body = re.sub(
        r'<p><img src="([^"]+)" alt="([^"]*)"[^>]*></p>',
        lambda m: f'<figure><img src="{m[1]}" alt="{m[2]}">'
                  + (f"<figcaption>{m[2]}</figcaption>" if m[2] else "") + "</figure>",
        body,
    )
    return body


def title_of(src, fallback):
    m = re.search(r"^#\s+(.+)$", src, re.M)
    return m.group(1).strip() if m else fallback


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("src", help="the markdown file, with its images at the paths it links")
    p.add_argument("--out", required=True, help="directory for the PDF")
    p.add_argument("--name", help="file name without extension (default: the markdown file's name)")
    p.add_argument("--paper", choices=sorted(cdp.PAPER_SIZES),
                   help="page size (default: guide.paper in the settings, else letter)")
    p.add_argument("--config", metavar="PATH", help="the settings file (default: the nearest .claude/doc-skills.json)")
    cdp.add_browser_arg(p)
    a = p.parse_args()
    try:
        guard_out.check(a.out)
        paper = cdp.paper(build_pdf.paper_of(a))
        with open(a.src, encoding="utf-8") as f:
            src = f.read()
        stem = os.path.splitext(os.path.basename(a.src))[0]
        title = title_of(src, stem)
        name = re.sub(r'[<>:"/\\|?*]', "-", a.name or stem)
        with open(os.path.join(ASSETS, "markdown.css"), encoding="utf-8") as f:
            css = f.read()
        os.makedirs(a.out, exist_ok=True)
        pdf_out = os.path.join(a.out, f"{name}.pdf")
        with cdp.launch(a.browser) as b:
            body = transform(render(b.page, src))
            body = build_pdf.inline_images(body, os.path.dirname(os.path.abspath(a.src)))
            html_out = os.path.join(b.profile, f"{name}.html")
            with open(html_out, "w", encoding="utf-8") as f:
                f.write(f'<!doctype html><html><head><meta charset="utf-8">\n<title>{html.escape(title)}</title>'
                        f"<style>{css}</style></head>\n<body>{body}</body></html>")
            data = cdp.print_to_pdf(b.page, html_out, {**paper, "footerTemplate": cdp.footer_template(title)})
        with open(pdf_out, "wb") as f:
            f.write(data)
    except (build_pdf.BuildError, guard_out.GuardError, settings.SettingsError, cdp.BrowserError, cdp.CDPError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"{len(data) // 1024} KB, {cdp.pdf_pages(data)} pages: {pdf_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
