# doc-skills

Agent skills that write documents about an application, whatever it is built with.

| Skill | Makes |
|---|---|
| [`click-path-guide`](skills/click-path-guide/SKILL.md) | A user guide with screenshots: numbered markers, the steps that match them, a PDF. |
| [`pr-summary`](skills/pr-summary/SKILL.md) | A pull request summary for readers who do not read code. |

The skills hold the method and the tools. What is particular to a project (its address, how to sign in, which requests are safe, the names of its areas) is in that project's own `.claude/doc-skills.json`: see [the settings](skills/click-path-guide/reference/settings.md).

## Using them

They need Python 3.10 or later; `click-path-guide` also needs a Chromium browser. They install no other packages.

- **As a plugin**, in Claude Code. The first line adds this repository as a place to install from, the second installs both skills:

  ```
  /plugin marketplace add njnaanep/agent-doc-skills
  /plugin install doc-skills@agent-doc-skills
  ```

- **As single skills:** copy a folder from `skills/` into `~/.claude/skills/` for every project, or into a project's `.claude/skills/`. Each folder works alone.
- **From a clone**, for one session: `claude --plugin-dir <this folder>`.

## Working on them

The rules are in [CLAUDE.md](CLAUDE.md). After cloning, turn on the git hooks and run the checks:

```bash
git config core.hooksPath .githooks
node scripts/check.mjs
```

The checks run on Windows, macOS and Linux. Guides of real applications have been made on Windows only.

## Licence

[MIT](LICENSE): use, change and share the skills, and keep the notice with them. The bundled libraries keep [their own licences](skills/click-path-guide/assets/vendor/LICENSES.md).
