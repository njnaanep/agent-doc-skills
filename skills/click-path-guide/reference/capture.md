# Writing a capture script

A capture script is a short Python file that opens screens and saves marked pictures. Start from `examples/capture_example.py`. Keep it in the output folder beside its pictures, not in the skill.

```python
import argparse, sys
sys.path.insert(0, r"<this skill's folder>/scripts")
import capture

p = argparse.ArgumentParser()
capture.add_args(p)     # --base --config --user --password-env --allow-remote --browser
p.add_argument("--out", required=True)
a = p.parse_args()
try:
    with capture.connect(a, out=a.out) as b:
        ...
except capture.ERRORS as e:
    sys.exit(f"error: {e}")
```

## The browser

The page is 1440 by 900 CSS pixels in the light scheme. Every coordinate is in CSS pixels, and every picture comes out at twice that size. A **target** is a CSS selector; `text="…"` narrows it to the element with that visible text, the whole text first, then part of it.

| Call | Does |
|---|---|
| `b.go("/contacts")` | Opens an address of the application and waits for the load event. The application may keep drawing after that. |
| `b.wait("table tbody tr")` | Waits until the target is visible (60 s, then an error; `timeout=10` sets another limit). Always wait for what you are about to shoot. |
| `b.sleep(1)` | A pause, for charts and animations to settle. |
| `b.click("button", text="New")` | Clicks the target. |
| `b.type("#search", "bolt")` | Replaces the content of a field. |
| `b.press("Escape")` | Presses a key: `Escape`, `Enter`, `Tab` or an arrow. |
| `b.mark(3, "button", text="New", where="left")` | Draws marker 3 at the target. A missing target is an error. |
| `b.unmark()` | Removes the markers. |
| `b.rect("dialog")` | The target's `{x, y, w, h}`, or `None`. |
| `b.clip("a3_new", x, y, w, h)` | Saves that part of the page as `a3_new.png`. |
| `b.shot("whole")` | Saves everything in view. |
| `b.size(1440, 1200)`, `b.full_height()` | Change the size of the page; `full_height()` fits the tallest part that scrolls. |
| `b.ev("document.title")` | Runs JavaScript in the page and returns the value. |
| `b.page.send(method, params)` | The DevTools Protocol, for anything else. |

**Addresses or clicks.** `go()` loads the page anew. An application that keeps its session only in memory forgets the sign-in then: move around with `click()` instead.

## Markers

`where` is `left` (default), `right`, `tl` or `tr` (a top corner), `b` (below) or `in` (inside, at the left). `dx` and `dy` move the marker. It stands beside the whole element: in a table that is the cell, whose end can be far from its text. The number is the step's number in the guide. A navigation removes the markers.

## Choosing the picture

- Measure with `b.rect()`; do not guess coordinates. Do not measure with `b.ev()` before it: what the settings hide may still take up room then.
- A `left` marker needs 30 pixels of room beside its target.
- Show a whole list or form across the page, and a menu, button or dialog as a small part with about 15 pixels of margin.
- For a button that saves, sends or deletes, take the picture before the click. The request is refused, so what follows is an error message.

## Recording what the screen says

Take names, columns and messages from the page, not from memory:

```python
seen["columns"] = b.ev("[...document.querySelectorAll('th')].map(e => e.textContent.trim())")
print(json.dumps(seen, indent=1, ensure_ascii=False))
```

Pass Python values into JavaScript with `json.dumps()`, and keep backslashes out of it.
