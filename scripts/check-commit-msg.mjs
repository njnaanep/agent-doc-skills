#!/usr/bin/env node
// commit-msg hook: enforce a Conventional Commits subject line.
// Run by .githooks/commit-msg; receives the path of the commit message file.
//
//   <type>(<scope>)?!?: <description>
//
// The scope's form is checked, its vocabulary deliberately not, so that a new area does not
// need a hook change.

import { readFileSync } from "node:fs";

const TYPES = ["feat", "fix", "test", "chore", "refactor", "docs", "perf", "ci", "build", "revert"];
const MAX_SUBJECT = 100;

const file = process.argv[2];
if (!file) {
  console.error("check-commit-msg: expected the commit message file path as an argument.");
  process.exit(1);
}

const subject =
  readFileSync(file, "utf8")
    .split(/\r?\n/)
    .find((line) => line.trim() !== "" && !line.startsWith("#")) ?? "";

// Commits git writes itself, and autosquash markers.
if (/^(Merge |Revert "|fixup! |squash! |amend! )/.test(subject)) process.exit(0);

const pattern = new RegExp(`^(${TYPES.join("|")})(\\([a-z0-9][a-z0-9-]*\\))?!?: \\S.*$`);
const problems = [];
if (!pattern.test(subject)) {
  problems.push("subject must look like `type(scope): description` or `type: description`");
}
if (subject.length > MAX_SUBJECT) {
  problems.push(`subject is ${subject.length} characters; keep it to ${MAX_SUBJECT} or fewer`);
}
if (/\.$/.test(subject)) {
  problems.push("subject must not end with a period");
}

if (problems.length > 0) {
  console.error("Commit message rejected (Conventional Commits):");
  for (const p of problems) console.error(`  - ${p}`);
  console.error(`\n  got:   ${subject || "(empty)"}`);
  console.error(`  types: ${TYPES.join(", ")}`);
  console.error("  e.g.:  fix(auth): end the open session when a user is deactivated");
  process.exit(1);
}
