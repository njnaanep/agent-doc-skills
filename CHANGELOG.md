# Changelog

## 0.1.5

- The skills are public, under the MIT licence. Each skill folder holds a copy of it.
- They can be installed as a plugin from GitHub; the README says how.
- `LICENSES.md` also holds the notices of the smaller libraries inside the bundled ones.

## 0.1.4

- The documents of `click-path-guide` say how to find out what a screen sends, what to do with a request that reads and also writes, and what to do about a notice of a lost connection that appears while the page starts.

## 0.1.3

- Markers and measures stay right when the settings `hide` an element that takes up room. Before, it was taken off the page only for the picture, so in the first picture after a page load the markers stood beside the wrong place.

## 0.1.2

- The browser gets a minute to start instead of 20 seconds, for slow or busy machines.

## 0.1.1

- A slash at the end of an address no longer gets it past a refusal that ends in `*`, such as `GET /items/delete/*`.
- The browser chooses its own debugging port. Before, another program could take the port first, and that program's address then led to the browser instead.
- As a result of that, pages can now tell that the browser is automated (`navigator.webdriver`).

## 0.1.0

First version.

- `click-path-guide`: marked screenshots of any web application, and the guide as a PDF or markdown. Every request that could write is refused unless the project allows it.
- `pr-summary`: a pull request summary for readers who do not read code, with a check of its length and wording.
