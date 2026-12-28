# Feature brief: the first two skills

## Goal

A person on any project can ask an agent for a click-path guide of a web application (screenshots with numbered markers, the matching steps, a PDF), or for a pull request summary that a non-technical reader understands. Both work whatever the application is built with, because everything particular to a project sits in that project's own settings file.

## Exit conditions

1. Nothing under `skills/` contains a term on the banned list in `tests/test_repository.py`: products, web and server frameworks, drive paths. Bundled libraries are exempt, and so are the skill's own tools (a Chromium browser, Python, git).
2. The unmodified `click-path-guide` skill makes a guide of two applications built with different stacks, each with only a settings file and a capture script of its own.
3. During a capture, a request that could write is refused unless the settings name it: from `fetch`, XHR, a form, a beacon, an unload, an iframe, a popup, a worker and a service worker. A WebSocket is refused unless the settings allow sockets. A test proves each against a server that records what reached it, and shows that the same request does arrive without the guard. A GET that changes something cannot be recognised; the skill says so, and the settings can name such addresses to refuse them. One more way stays open, and the skill says so: a WebRTC connection through a relay over TCP, which looks like any other encrypted connection.
4. A run refuses a host that is not this machine, unless `--allow-remote` is passed on that run. It also refuses when the settings name a proof that the system is a test copy and the page does not show it.
5. No password is read from a file or an argument, or printed.
6. Output inside a git work tree is refused unless that tree ignores it.
7. `check_summary.py` accepts a summary that keeps the length and wording rules and names each rule a bad one breaks.
8. Both skills work without a settings file: the guide takes the address as an argument, the summary takes the area names from the application.
9. `node scripts/check.mjs` passes.

## Out of scope

- Publishing. It was left out of the first version and decided later: see Decisions.
- Changing the original skill (an earlier one, made for a single application, that this one grew out of), or the projects that use it.
- Sign-in through another company's page or with a second factor. A capture script can do it; the settings cannot.
- Desktop and mobile applications.

## Files

- `skills/click-path-guide/`: `SKILL.md`, `scripts/` (browser, capture, builders, viewer, output guard), `reference/`, `assets/`, `examples/`
- `skills/pr-summary/`: `SKILL.md`, `assets/`, `scripts/check_summary.py`
- `tests/`: Python `unittest`, standard library only; browser tests against a local server
- `.claude/`, `.githooks/`, `scripts/`, `.github/`, `Documentation/`: the working rules, taken from the boilerplate

## Open questions

| Question | Default |
|---|---|
| Where does a project keep its settings? | `.claude/doc-skills.json`, or any path with `--config` |
| Which browser? | The first Chromium browser found (Edge, Chrome, Chromium), or `--browser` |
| Which paper? | A4 or US Letter with `--paper`; Letter if not given, as before |

## Decisions

- One repository for both skills, installable as one plugin (owner, 2026-12-28).
- Independent of the technology stack (owner, 2026-12-28).
- Built with the boilerplate's working rules (owner, 2026-12-28). Its rules for React, .NET and Postgres do not apply. Its guard hooks are copied; their settings are cut to this repository.
- Public under the MIT licence, with a marketplace entry, in a new repository with a new history (owner, 2026-12-28). The owner confirmed that the source material is theirs to publish.
- The settings name allowed requests by method and address, optionally with a pattern for the body. A system that reads through POST and decides by the body can pass a function from its capture script instead.
- Made by the builder, open to change: the rest of this list.
- Python's standard library only, so that using a skill installs nothing. Git's own `core.hooksPath` replaces lefthook, because nothing else here needs a package manager.
- Every request that could write is refused by default. The original refused a list of known addresses, which only works for the one system it was written for.
