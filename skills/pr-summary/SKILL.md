---
name: pr-summary
description: Write the summary of a pull request, merge request or release for readers who do not read code - what changed for them, by area of the product, in a few short lines. Use when asked for a non-technical PR description, a summary of a change for managers, staff or a client, or to rewrite a technical one in plain language. Works with any codebase and any code host.
license: MIT, see LICENSE
---

# Pull request summary

For readers who skim and decide in seconds: managers, staff, clients. The result is short markdown that says what they can do now, not what was edited.

It does not replace a project's own pull request template, which is for reviewers. If there is one, fill that in as well, and put this text where the template asks for a summary, or give it separately.

## Steps

1. **Read the change.** The diff against the branch it goes into and its commit messages, or the released changes. Read the code where a message is vague: the summary states what the change does, not what a message claims.
2. **Name the areas** as the readers see them. Take them from `areas` in the project's `.claude/doc-skills.json`; if there is none, from the menus and headings on screen. Never use the names of folders or packages.
3. **Keep what a reader can notice.** New abilities, changed behaviour, fixed faults. Leave out refactoring, tests, upgrades and anything that shows nowhere.
4. **Write it** in the shape of `assets/summary-template.md`:
   - one heading for each area that changed, with at most four bullets;
   - each bullet one line of at most 20 words, about the outcome: "Sales can now …", "Staff see …";
   - an abbreviation is spelled out the first time;
   - a last line, "What you need to do", only if somebody must act.
5. **Check it:** `python <skill>/scripts/check_summary.py <file>`, where `<skill>` is the full path of this skill's folder. Run it from the project's folder, so that its settings are found, or name them with `--config <file>`. `-` reads standard input. It finds broken length rules, technical words and leftovers. It cannot tell whether a statement is true or an abbreviation is explained: read it once more for that.
6. **Give the text to the user.** Post it to the code host only when asked to.

If nothing in the change can be noticed, write that in one line and stop: "No visible change: this prepares the reports for a later release." Do not invent a benefit.

## Words

The check refuses words that mean something to programmers only: migration, branch, module, field, model, backfill, refactor, endpoint, repository, commit, and version numbers, file names, code and commit ids. Where such a word belongs to the readers' own language, as a bank's branch does, list it under `allowedWords` in the settings.
