---
name: ship-change
description: Take a finished change to an open pull request with commits, checks and a filled-in template. Use when the owner asks to commit, push, ship or open a pull request.
argument-hint: "[short description of the change]"
---

# Ship a change

Change, if described: $ARGUMENTS

The trunk is the branch named by `trunk` in `.claude/hooks/guard.config.json`; it is written `<trunk>` below. Pushing needs the owner's request: calling this skill is one, a finished change alone is not.

## 1. Confirm that the change is finished

The default loop in the root `CLAUDE.md` comes first. Do what is missing before you go on.

- The tests for the change are written.
- `node scripts/check.mjs` passes on the code as it is now.
- The `code-reviewer` agent has reviewed this code and found no blocker. If the code changed in substance after the review, have it reviewed again.

## 2. Branch and commit

1. Run `git status --short` and `git diff`. Leave out what does not belong to the change. If a secret or an `.env` file shows up, stop and report it.
2. If you are on the trunk, create a branch: `<type>/<short-description>`, such as `feat/dark-screenshots`. Branch from an up-to-date trunk, not from another feature branch.
3. Stage files by name, never with `git add -A` or `git add .`.
4. Make one commit for each logical change, with its tests in the same commit.
5. Write the subject as `type(scope): description`. `scripts/check-commit-msg.mjs` enforces this:
   - The type is one of feat, fix, test, chore, refactor, docs, perf, ci, build, revert.
   - The scope is optional: lower case letters, digits and hyphens. Use the skill or area, such as `guide`, `summary` or `repo`. An `!` before the colon marks a breaking change.
   - The subject has at most 100 characters and does not end with a period.
6. Say in the body what changed and why, when the subject does not.

## 3. What never happens

- No push to the trunk, no force-push, no `--no-verify`, no `LEFTHOOK=0`.
- No merge, unless the owner says so for this pull request and every check on it is green (`gh pr checks <number>`; pending is not green). Never `--admin`, never `--auto`.
- No tag and no release from this skill.

The hooks refuse most of these. When a command is refused, report it; do not look for another way to run it. When a git hook fails, correct what it reports.

## 4. Conflicts with the trunk

Merge the trunk into the branch and resolve by hand only what you understand. Then run the checks again.

## 5. Open the pull request

1. Push the branch: `git push -u origin <branch>`. The pre-push hook runs the checks, which takes about a minute and a half, and several minutes with fewer than eight processor cores.
2. Copy `.github/pull_request_template.md` to a file outside the repository and fill in every section. Tick only what you have evidence for; leave the rest unticked and say why.
3. Create it. The title follows the commit subject rules, because a squash merge makes it the commit on the trunk:

   ```bash
   gh pr create --base <trunk> --title "<type(scope): description>" --body-file <file>
   ```

## 6. Report and stop

Give the link, the result of the checks and of the review, and anything left unticked. The owner merges.
