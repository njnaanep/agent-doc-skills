// The guard hooks are copies from the owner's web application boilerplate, a private repository
// that holds their full test suite. Tested here is what this repository sets: guard.config.json, and that the hooks read it.
// Update a hook by copying it again, not by editing it.

import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const HOOKS = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HOOKS, "../..");
const ALLOW = 0;
const BLOCK = 2;

function hook(file, input) {
  const r = spawnSync(process.execPath, [path.join(HOOKS, file)], {
    input: JSON.stringify({ cwd: ROOT, ...input }),
    env: { ...process.env, CLAUDE_PROJECT_DIR: ROOT },
    encoding: "utf8",
  });
  return r.status;
}
const edit = (file) => hook("guard-paths.mjs", { tool_name: "Edit", tool_input: { file_path: path.join(ROOT, file) } });
const shell = (command, agent) =>
  hook("guard-bash.mjs", { tool_name: "Bash", tool_input: { command }, ...(agent && { agent_type: agent }) });

test("files", () => {
  assert.equal(edit("skills/click-path-guide/scripts/rules.py"), ALLOW);
  assert.equal(edit("skills/click-path-guide/assets/vendor/pdf.min.mjs"), BLOCK);
  assert.equal(edit(".env"), BLOCK);
  assert.equal(edit(".git/config"), BLOCK);
});

test("commands", () => {
  assert.equal(shell("git push origin feat/x"), ALLOW);
  assert.equal(shell("git push origin main"), BLOCK);
  assert.equal(shell("git push --force origin feat/x"), BLOCK);
  assert.equal(shell("git commit --no-verify -m x"), BLOCK);
});

test("the reviewer only reads", () => {
  assert.equal(shell("git diff main...HEAD", "code-reviewer"), ALLOW);
  assert.equal(shell("git commit -m x", "code-reviewer"), BLOCK);
});
