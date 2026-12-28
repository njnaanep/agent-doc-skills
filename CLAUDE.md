# CLAUDE.md

Guidance for Claude Code when working in this repository. The working rules come from the web application boilerplate; its rules for a web app, an API and a database have no counterpart here.

## What this is

Two agent skills, installable together as a plugin. A skill holds a method and its tools and knows nothing about the application it is used on. What is particular to a project is in that project's `.claude/doc-skills.json`.

## Layout

```
.claude-plugin/            plugin.json (holds the version), marketplace.json (makes the repository installable)
skills/click-path-guide/   SKILL.md, scripts/, reference/, assets/ (vendor/ holds bundled libraries), examples/
skills/pr-summary/         SKILL.md, scripts/, assets/
tests/                     Python unittest; support.py holds the application the tests run against
scripts/                   check.mjs (the checks), check-commit-msg.mjs
.claude/                   Guard hooks, the reviewer agent and its checklist, the ship-change skill
.githooks/                 commit-msg, pre-push; on after `git config core.hooksPath .githooks`
Documentation/             briefs/, definition-of-done.md
```

## Commands

```bash
node scripts/check.mjs                 # everything; about a minute and a half, longer with fewer than eight cores
node scripts/check.mjs --only fast     # without the tests that start a browser; seconds
cd tests && python -m unittest test_rules   # one file
```

## Rules

1. **Independent.** Nothing under `skills/` names a product, a framework or a code host, or assumes an operating system. `tests/test_repository.py` holds the list of banned names; add to it when a new one turns up. This repository is public: a name that must not be public goes into `tests/private-names.txt`, which git ignores, and then no file here may hold it. The test sees only the files as they are now, not earlier commits, commit messages or pull requests, and it is skipped where the list is missing, as in a new clone. A name that was committed must leave the commits too, before the push.
2. **Alone.** Each skill folder works when it is copied out by itself. It imports only Python's standard library and its own scripts. The two skills share the settings file, not code. Each holds a copy of `LICENSE`.
3. **Refuse by default.** A request that could write, an address that is not this machine and an output folder that git tracks are refused unless somebody names the exception. When a decision fails, or something cannot be read, the answer is no. The guard outlives the script: `tunnel.py` cuts the browser off before it closes or when the script dies. Never turn a refusal into a warning.
4. **Every way out has a test, twice.** A channel a page can write through has a case in `CHANNELS` in `tests/support.py`. It runs with the guard, where the write must not arrive, and without it, where it must. A case that never arrives proves nothing. One way is known to be open, and `SKILL.md` says so: a WebRTC connection through a relay over TCP, which looks like any other encrypted connection.
5. **Passwords** come from an environment variable named on the command line. They are never an argument, in a file or in a message.
6. **Settings.** An unknown key is an error. A new key goes into `settings.py`, `reference/settings.md` and, where it helps, the example.
7. **Documents match the code.** `SKILL.md` and the references are what an agent goes by: a change of behaviour changes them in the same commit.
8. **Bundled libraries** are replaced whole, never edited here. `LICENSES.md` beside them says which version each is and how it differs from the published file.
9. **Plain words** in documents and messages, for readers whose first language may not be English.

## Testing

- A change arrives with its tests, and a fix with a test that failed before it.
- When a test shows a bug, report the bug. Never weaken a test to make it pass.
- Wait for a condition, not for a fixed time.
- How many test files run side by side depends on the processor cores, three at most (`AT_ONCE` in `check.mjs`). More make each other fail.

## The default loop

1. **Brief:** for a change of more than a few files, one page in `Documentation/briefs/`, with exit conditions somebody can check.
2. **Build** the change together with its tests.
3. **Check:** `node scripts/check.mjs`.
4. **Review:** the `code-reviewer` agent reads the diff against the brief, independently and read-only. Fix what it finds.
5. **Pull request:** the `ship-change` skill. Commits follow Conventional Commits.
6. **Merge:** the owner merges. An agent never merges without being told to, and never pushes to `main`.

## What is enforced, and where

| Rule | Enforced by |
|---|---|
| `main` changes only by pull request, with CI green on Linux, Windows and macOS; no force-push, no deletion, no exception for the owner | The ruleset "Protect the default branch" on GitHub |
| No push to `main`, no force-push, no `--no-verify`; the reviewer's shell only reads | `.claude/hooks/guard-bash.mjs` |
| No edits to `.env` files, bundled libraries or git's own files | `.claude/hooks/guard-paths.mjs` |
| Conventional Commits | `.githooks/commit-msg` |
| Everything `check.mjs` runs, before a push | `.githooks/pre-push`, `ci.yml` |
| Rules 1, 2 and 6, this file's length, links, the version, the licence copies, the marketplace entry | `tests/test_repository.py` |

The ruleset names the three CI checks as GitHub shows them, such as `check (windows-latest)`. When a job or a system in `ci.yml` is renamed, added or removed, change the ruleset as well: a required check that never reports blocks every pull request.

The hooks are copies from the boilerplate, a private repository of the owner, which holds their full tests. The owner updates one by copying it again. Anybody else: report a fault in a hook as an issue.
