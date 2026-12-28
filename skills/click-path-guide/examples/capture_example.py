"""The smallest capture: one screen, whole, with a marker on one element, and that element close up.

    python capture_example.py --base http://localhost:8080 --path / --target h1 --out <dir>

Writes screen.png and target.png. Copy it and put your own screens between the comments.
"""

import argparse
import json
import os
import sys

# In a copy, give the full path of the skill's scripts folder instead.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import capture  # noqa: E402

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
capture.add_args(p)
p.add_argument("--out", required=True, help="folder for the pictures")
p.add_argument("--path", default="/", help="the screen to open (default: /)")
p.add_argument("--target", default="h1", help="selector of the element to mark (default: h1)")
a = p.parse_args()

try:
    with capture.connect(a, out=a.out) as b:
        seen = {}

        # Step 1: open the screen.
        b.go(a.path)
        b.wait(a.target)
        b.sleep(0.5)
        b.mark(1, a.target)
        print(b.shot("screen"))
        r = b.rect(a.target)
        print(b.clip("target", max(0, r["x"] - 30), max(0, r["y"] - 15), r["w"] + 45, r["h"] + 30))
        seen["title"] = b.ev("document.title")

        # Step 2, and so on.

        print(json.dumps(seen, indent=1, ensure_ascii=False))
except capture.ERRORS as e:
    sys.exit(f"error: {e}")
