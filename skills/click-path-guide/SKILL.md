---
name: click-path-guide
description: Build a click-path guide for a web application - screenshots with numbered markers and the steps that match them - and print it to PDF. Use when asked for a click-path guide, a how-to or user guide with screenshots, or a walkthrough of a screen, for general users (a PDF) or technical readers (markdown with images). Works with any web application that a Chromium browser can open, whatever it is built with.
license: MIT, see LICENSE; the bundled libraries keep their own, see assets/vendor/LICENSES.md
---

# Click-path guide

Two outputs, by audience:

- **General users** get a PDF built from `assets/guide-template.html`: a header, lettered sections, numbered steps beside the screenshots, and notes.
- **Technical readers** get markdown with its images, and a PDF of it.

Run the commands below **from the project's folder**, so that its settings are found; `<skill>` stands for the full path of this skill's folder. From anywhere else, add `--config <project>/.claude/doc-skills.json` to `capture.py`, your capture script, `build_pdf.py` and `build_md.py`. They need Python 3.10 or later (`python3` on macOS and Linux) and a Chromium browser: Edge, Chrome, Chromium or Brave. Nothing is installed.

## Before the first run

```
python <skill>/scripts/cdp.py --selftest
```

It opens the browser on a blank page, takes a screenshot and exits. If no browser is found, pass `--browser "<path>"` to this and every other script, or set `DOC_SKILLS_BROWSER`.

## What is particular to the project

Look for `.claude/doc-skills.json` in the project. It holds the address, how to sign in, the proof that the system is a test copy, and the requests a capture may send. `reference/settings.md` explains each key; `examples/doc-skills.json` is a filled-in one. Without the file, pass `--base`, and only screens that need no sign-in can be captured.

If the project has none, offer to write it. Find the sign-in form's selectors by reading the application's code or its page. Do not guess which requests are safe: read what was refused, find out in the code what each one does, and allow only those that change nothing. `--check` shows what is refused up to the end of the sign-in. For what the screens send after that, see "Finding out what a screen sends" in `reference/settings.md`.

Ask the user for what you cannot find:

- who reads the guide, and which tasks it walks through;
- which user to capture as. Use the role the guide is for: an administrator sees menus that other users never do;
- the password, in an environment variable that you pass by name (`--password-env NAME`). Never write a password into a file, and never ask for one in the chat for a system that holds real data.

The skill never starts, stops or changes the application. If it is not running, ask the user to start it.

## Guards: do not work around them

- **Requests that could write are refused.** Everything except GET, HEAD and OPTIONS fails unless the settings or the capture script allow that request, in the page, its frames, popups and workers. Sockets are closed. The guard holds until the browser has ended, also when the script is stopped half way. You can type into a form to show it filled in; it is not saved. Each run prints the method and the address, without its query, of what it refused, each once. A closed socket is not in that list.
- **What this cannot see:** a GET that changes something, such as a sign-out link. Name those under `refuseRequests`. Also a video or data connection between browsers (WebRTC) that goes through a relay server: direct ones are closed, relayed ones are not. An application that works over a socket needs `allowSockets`, and then nothing stops a write that goes through it: use a copy that may be changed.
- **This machine only.** Another address, and a page that leads to one, is refused unless the user asks for `--allow-remote` on that run. Do not add it on your own. A local address can still belong to an application that is connected to a live database; `testCopyProof` in the settings is how a project rules that out.
- **Output stays out of version control.** An `--out` inside a git work tree is refused unless that tree ignores it, because screenshots show whatever the database holds, real names included.

## The loop

1. **Plan the guide.** List the tasks the reader needs and the clicks of each, in the reader's words. Number the steps through the whole guide: the markers use the same numbers. Show the user the list before capturing.
2. **Check the way in:** `python <skill>/scripts/capture.py --check --user … --password-env …`
3. **Write a capture script.** Copy `examples/capture_example.py` into the output folder and add a block for each screenshot: go to the screen, wait for it, mark, shoot. Record the labels and counts the screen shows, so that the text matches it. Read `reference/capture.md` first.
4. **Run it and look at every picture.** Each marker sits on its target, and each picture shows enough around it to find the place.
5. **Write the guide.** For a PDF, copy `assets/guide-template.html` beside the pictures and fill it in. For markdown, write a `.md` file beside them. `reference/outputs.md` covers both.
6. **Build it:**
   - `python <skill>/scripts/build_pdf.py <dir>/guide.html --out <dir>`
   - `python <skill>/scripts/build_md.py <dir>/guide.md --out <dir>`
7. **Look at every page:** `python <skill>/scripts/look.py "<pdf>"` writes each page as a picture. Cut-off figures and bad page breaks show up only here. Fix, rebuild, look again.
8. **Deliver.** Give the paths. Say which user and which system the pictures came from, and name anything you could not capture and why.

Pictures made by another tool work as well: put them in the output folder and start at step 5.

## Scripts

| Script | Does |
|---|---|
| `scripts/capture.py` | Signs in, guards, and gives a capture script its `Browser`. `--check`. |
| `scripts/settings.py` | Reads and checks the settings file. |
| `scripts/rules.py` | Decides which requests may be sent. |
| `scripts/cdp.py` | Finds, starts and talks to the browser. `--selftest`. |
| `scripts/tunnel.py`, `scripts/keep.py` | Used by the others: cut the browser off and close it when the script that uses it ends. |
| `scripts/build_pdf.py`, `scripts/build_md.py` | Build the PDF from HTML or markdown. |
| `scripts/look.py` | Turns PDF pages into pictures. |
| `scripts/guard_out.py` | Checks an output folder. |

A script that refuses or fails exits with 2 and one line that starts with `error:`.

## When something goes wrong

| Message or symptom | Cause and fix |
|---|---|
| `settings: none found` | The command ran outside the project, so none of its refusals apply. Run it from the project's folder or pass `--config`. |
| `leads to another machine` | The application sends the browser to a public address, often from a base address in its own configuration. Ask the user to correct the copy. |
| `refusing to sign in` | The form is on another address than `baseUrl`. Correct `baseUrl`, or see "Signing in from the capture script" in `reference/settings.md`. |
| `sign-in … did not finish` | A wrong user, password or selector, or the sign-in request is not listed. The message names what was refused. |
| `timed out … waiting for` | The screen never showed that element. Take `b.shot("debug")`. If requests were refused, the screen may read its data through one of them. |
| A list stays empty | The same: the application reads through POST. See "Applications that read through POST" in `reference/settings.md`. |
| The application says that it is offline | It takes a refused request or a closed socket for a lost connection. If a click sends the request, take the pictures before it, or start again with a new `connect()`. If the page sends it while it starts, allow the request with which the application checks its connection, provided that it only reads, and give the notice time to go with `b.sleep()`; `b.wait()` waits only for something to appear. A closed socket has no request to allow: name its notice under `hide`. |
| `does not contain …, the proof that this is a test copy` | The address is not the test copy. Do not remove the setting; ask the user. |
| `refusing --out` | The folder is tracked by git. Choose another, or an ignored one. |
| `the browser refused the remote-debugging port` | The port did not open within a minute. A policy of the machine forbids it, or the browser is a snap package on Linux, which cannot share its files with these scripts. Try another browser with `--browser`. |
| Code prints blank in the PDF | The browser chose a font it cannot print. Keep Consolas first in `assets/markdown.css`. |
