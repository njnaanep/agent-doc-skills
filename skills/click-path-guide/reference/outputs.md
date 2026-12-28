# Outputs

## PDF for general users — `assets/guide-template.html`

Copy the template next to the PNGs, fill it in, then run
`python <skill>/scripts/build_pdf.py <dir>/guide.html --out <dir>`. The build:

- puts `assets/base-style.css` where `<!--STYLE-->` is;
- inlines every relative `<img src>` (a missing image is an error);
- warns about every `[Placeholder]` left in the text;
- prints US Letter pages, or A4 with `--paper a4` or `guide.paper` in the settings. The PDF is
  tagged and has bookmarks.

The PDF is named `<title> - Click Path Guide.pdf` after the page's `<title>`; `--name`
overrides that.

### Blocks

| Markup | Use |
|---|---|
| `<header>` with `.eyebrow`, `h1`, `.lede`, `.who` (two `div`s, each opening with a `<b>` label) | The opening: what the app is for, who can do what. Keep the lede's `.badge-key` sentence. It explains the markers. |
| `<section>`, `<section class="pb">` | One task per section. `.pb` starts a new page; use it when a section would otherwise start low on a page. |
| `h2` with `<span class="tag">A</span>` and `<span class="where">` | The section title, its letter, and a muted note of where on screen. |
| `<ol>` of `<li><span class="n">7</span><div>…</div></li>` | Steps. The `.n` number must equal the screenshot's marker number. |
| `.path` | A navigation path, e.g. `Home → Contacts`. |
| `.click` | The thing to click or type, in bold. |
| `.desc` | The explanation under a step, muted. |
| `<figure class="fig"><img src="x.png"><figcaption>` | A screenshot. Full column width unless styled. |
| `.split` / `.split.narrow` | Steps on the left, a figure on the right (3.05in, or 2.7in for narrow). For small crops. |
| `.pair` / `.pair.even` | Two figures side by side. |
| `.note` with `h3` and `ul` | A callout: rules, caveats, "good to know". |
| `table.obj-table` | A plain table (a quick finder, an old-to-new mapping). |
| `.kbd` | A key or a small on-screen button, e.g. `×`. |
| `.status` with `.s-pending`, `.s-sent`, `.s-failed`, `.s-partial`, `.s-muted` | Small coloured state chips. |
| `<footer>` | The last line. |

### Layout rules

- Full-width shots (lists, whole forms) go in a `.fig` across the column. Small crops (a tile, a
  button, a dropdown) go in a `.split` beside their steps, or get a `style="width:52%"`, so they
  print near life size.
- A figure never breaks across pages: it moves whole to the next page. A section full of tall
  figures leaves white space. Move a figure, shrink it with a `width:` style, or add `.pb`.
- Step numbers run through the whole guide (1, 2, 3 … across sections), matching the markers.
- Keep the text in the reader's words: what to click, what happens, what to do if it is missing.

## Markdown for technical readers

Write `guide.md` next to the PNGs. The markdown and its PNGs are the deliverable; the PDF is a
convenience. Run `python <skill>/scripts/build_md.py <dir>/guide.md --out <dir>`.

- An image alone on its own line, `![Caption text](shot.png)`, becomes a figure with the alt
  text as its caption. Inside a sentence it stays inline.
- Captures are 2× pixels. A figure is capped at the column width and 8.4in tall, but a small
  crop prints at twice its on-screen size. To print it life-size, use raw HTML with half the
  pixel width: `<img src="tile.png" width="164">` for a 328-pixel-wide PNG.
- `- [ ] item` prints as an empty checkbox.
- A link to another `.md` file keeps its words and loses the link. `https://` links stay.
- `#`, `##` and `###` headings get ids (lower case, punctuation dropped, spaces to hyphens), so
  `[see Setup](#setup)` works in the PDF.
- Raw HTML is allowed. `assets/markdown.css` also styles outlined callouts drawn over a shot
  (`.shotwrap`, `.cbox`, `.cal`); its comment shows the markup.
- The PDF is US Letter or A4, as above, with the first `#` heading in the footer on the left and
  "Page N of M" on the right.

## Looking at the pages

`python <skill>/scripts/look.py "<pdf>"` renders every page to `<pdf name>-pages/page-NN.png`.
`--pages 2-4` renders only those pages, and `--scale 2` gives more detail. View every page and
check:

- Every page: no figure cut off, no heading alone at the foot of a page, no near-empty page
  left by a figure that moved.
- Every figure: markers legible, numbers matching the steps beside them, nothing important
  clipped at the edges.
- Text: no `[placeholder]` left, no code span printed blank, names and labels as the
  screenshots show them.
- Page count: plausible for the content. A doubled count usually means 2× images printing
  oversize.

Fix the source and rebuild. Then look again.
