"""Check a pull request summary against the rules for readers who do not read code.

    python check_summary.py summary.md [--config PATH]        - reads standard input

Prints one line for each broken rule. Exits 0 when there is none, 1 when there is, and 2 when the
check could not run. The settings file is optional: .claude/doc-skills.json in the current folder
or the nearest one above, where "areas" lists the headings allowed and "allowedWords" the words.
"""

import argparse
import json
import os
import re
import sys

MAX_WORDS = 20
MAX_BULLETS = 4
MAX_LINES = 25
ACTION = "**What you need to do:**"
WORDS = ("migration", "branch", "module", "field", "model", "backfill", "refactor", "endpoint", "repository", "commit")
PLURAL = {"branch": "branch(?:es)?", "repository": "repositor(?:y|ies)", "refactor": r"refactor\w*",
          "backfill": "backfill(?:s|ed)?"}
TRACES = (
    ("code", r"`[^`]*`"),
    # Not a date (28.12.2026, 28.12.26) and not a number in groups of three (1.250.000).
    ("a version number", r"(?i)\bv\d+(?:\.\d+)*\b|\bversion \d+(?:\.\d+)*\b|(?<![\d.])(?!\d{1,2}\.(?:0?[1-9]|1[0-2])\.(?:\d{4}|[2-9]\d)(?!\.?\d))"
                         r"(?!\d{1,3}(?:\.\d{3})+(?!\.?\d))\d+(?:\.\d+){2,}"),
    ("a commit id", r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b"),
    ("a file name", r"\b[\w-]+\.(?:py|js|mjs|ts|tsx|jsx|cs|java|rb|php|go|rs|sql|xml|json|ya?ml|css|html|sh)\b"),
    ("a placeholder", r"\[[^\]]+\](?!\()"),
    ("a comment", r"<!--"),
    ("an empty answer", r"(?i)(?<!\w)n/a(?!\w)"),
)


def check(text, areas=(), allowed=()):
    """The broken rules, as lines."""
    problems = []
    lines = [(n, line.strip()) for n, line in enumerate(text.splitlines(), 1) if line.strip()]
    if not lines:
        return ["the summary is empty"]
    allowed = {w.lower() for w in allowed}
    words = [(w, re.compile(rf"\b{PLURAL.get(w, w + 's?')}\b", re.I)) for w in WORDS]

    def too_long(n, words_in, what):
        count = len(words_in.split())
        if count > MAX_WORDS:
            problems.append(f"line {n}: {what} has {count} words; {MAX_WORDS} at most")

    area, bullets = None, 0

    def close_area():
        if area and not bullets:
            problems.append(f"line {area[0]}: {area[1]!r} has no bullet")
        if area and bullets > MAX_BULLETS:
            problems.append(f"line {area[0]}: {area[1]!r} has {bullets} bullets; {MAX_BULLETS} at most")

    headed = any(line.startswith("#") for _, line in lines)
    for i, (n, line) in enumerate(lines):
        heading = re.match(r"#+\s*(.*)", line)
        bullet = re.match(r"[-*+]\s+(.*)", line)
        if heading:
            close_area()
            area, bullets = (n, heading[1]), 0
            if areas and heading[1].lower() not in {a.lower() for a in areas}:
                problems.append(f"line {n}: {heading[1]!r} is not one of the areas in the settings: {', '.join(areas)}")
        elif line.startswith(ACTION):
            if not line[len(ACTION):].strip():
                problems.append(f"line {n}: the last line asks for nothing; delete it")
            if i != len(lines) - 1:
                problems.append(f"line {n}: \"What you need to do\" is the last line")
        elif bullet:
            bullets += 1
            too_long(n, bullet[1], "the bullet")
            if not area:
                problems.append(f"line {n}: a bullet without an area above it")
        elif not headed and len(lines) == 1:
            too_long(n, line, "the line")
        else:
            problems.append(f"line {n}: expected a heading or a one-line bullet: {line[:50]!r}")
        # A reader sees the text of a link, not its address.
        seen = re.sub(r"\]\([^)]*\)", "](x)", line)
        seen = re.sub(r"https?://\S+", "", seen)
        for word, pattern in words:
            found = next((m[0] for m in pattern.finditer(seen) if not {word, m[0].lower()} & allowed), None)
            if found:
                problems.append(f"line {n}: technical word {found!r}")
        for what, pattern in TRACES:
            found = re.search(pattern, seen)
            if found:
                problems.append(f"line {n}: {what}: {found[0]!r}")
    close_area()
    if len(lines) > MAX_LINES:
        problems.append(f"{len(lines)} lines; {MAX_LINES} at most, to fit one screen")
    return problems


def settings(path=None):
    """(the settings, the file they are from or None)"""
    folder = os.getcwd()
    while not path:
        candidate = os.path.join(folder, ".claude", "doc-skills.json")
        if os.path.isfile(candidate):
            path = candidate
        elif os.path.dirname(folder) == folder:
            return {}, None
        folder = os.path.dirname(folder)
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected an object")
    for key in ("areas", "allowedWords"):
        value = data.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError(f"{path}: {key} must be a list of strings")
    return data, os.path.abspath(path)


def main():
    # A pipe on Windows has an encoding that cannot hold every character a summary may use.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("src", help="the summary, or - for standard input")
    p.add_argument("--config", metavar="PATH", help="the settings file")
    a = p.parse_args()
    try:
        s, path = settings(a.config)
        if a.src == "-":
            text = sys.stdin.buffer.read().decode("utf-8-sig")
        else:
            with open(a.src, encoding="utf-8-sig") as f:
                text = f.read()
    except (OSError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"settings: {path}" if path else "settings: none found in this folder or above it", file=sys.stderr)
    problems = check(text, s.get("areas", ()), s.get("allowedWords", ()))
    for line in problems:
        print(line)
    if not problems:
        print("ok")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
