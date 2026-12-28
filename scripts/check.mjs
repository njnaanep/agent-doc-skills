#!/usr/bin/env node
// The checks: one command, run by the pre-push hook and by ci.yml.
//
//   node scripts/check.mjs              everything
//   node scripts/check.mjs --only fast  without the tests that start a browser
//   node scripts/check.mjs --list       print the steps and exit
//
// Needs Node, Python 3.10 or later, git and a Chromium browser. Steps run side by side, a few at a
// time; the output of one that fails is printed at the end. Exits 1 when a step failed, 2 for a
// wrong option or a missing tool.

import { spawn, spawnSync } from "node:child_process";
import { existsSync, readdirSync } from "node:fs";
import { availableParallelism } from "node:os";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

process.chdir(resolve(dirname(fileURLToPath(import.meta.url)), ".."));

// Every browser is several processes. With too many side by side, they slow each other down until
// waits run out: on two processor cores, three files at once took longer than two, and a browser
// needed more than 20 seconds to start.
const CORES = availableParallelism();
const AT_ONCE = CORES >= 8 ? 3 : CORES >= 4 ? 2 : 1;
// Longest first, so that none of them starts last.
const BROWSER_TESTS = ["test_guard_on", "test_guard_off", "test_capture", "test_lifetime", "test_outputs", "test_example"];

function fail(message) {
  console.error(`[check] ${message}`);
  process.exit(2);
}

let options;
try {
  options = parseArgs({ options: { only: { type: "string" }, list: { type: "boolean" } } }).values;
} catch (error) {
  fail(error.message);
}
if (options.only !== undefined && options.only !== "fast") fail(`--only ${options.only}: the one group is "fast"`);

// `python3` on Windows may be a stub that only opens the store, so each name is tried.
const python = ["python3", "python"].find((name) => {
  const r = spawnSync(name, ["-c", "import sys; print(sys.version_info >= (3, 10))"], { encoding: "utf8" });
  return r.status === 0 && r.stdout.trim() === "True";
});
if (!python) fail("Python 3.10 or later was not found");

const tests = readdirSync("tests")
  .filter((file) => /^test_.+\.py$/.test(file))
  .map((file) => file.slice(0, -3));
for (const name of BROWSER_TESTS) {
  if (!tests.includes(name)) fail(`tests/${name}.py is listed here and does not exist`);
}
const fast = tests.filter((name) => !BROWSER_TESTS.includes(name));
const unittest = (names) => [python, ["-W", "error::ResourceWarning", "-m", "unittest", ...names], "tests"];

const steps = [
  ...(options.only === "fast" ? [] : BROWSER_TESTS.map((name) => [name, ...unittest([name])])),
  ["guard hook settings", process.execPath, ["--test", ".claude/hooks/guard-settings.test.mjs"], "."],
  [fast.join(", "), ...unittest(fast)],
];

if (options.list) {
  for (const [name] of steps) console.log(name);
  process.exit(0);
}

// In a git hook these name this repository, and a test that makes its own would work on this one.
const { GIT_DIR, GIT_WORK_TREE, GIT_INDEX_FILE, GIT_PREFIX, ...environment } = process.env;

const started = Date.now();
const failures = [];
const queue = [...steps];
async function worker() {
  for (let step = queue.shift(); step; step = queue.shift()) {
    const [name, command, args, cwd] = step;
    const begun = Date.now();
    const output = [];
    const code = await new Promise((done) => {
      const child = spawn(command, args, { cwd, env: { ...environment, PYTHONDONTWRITEBYTECODE: "1" } });
      child.stdout.on("data", (data) => output.push(data));
      child.stderr.on("data", (data) => output.push(data));
      child.on("error", (error) => {
        output.push(Buffer.from(String(error)));
        done(1);
      });
      child.on("close", done);
    });
    console.log(`[check] ${code === 0 ? "ok    " : "FAILED"} ${name} (${Math.round((Date.now() - begun) / 1000)} s)`);
    if (code !== 0) failures.push([name, Buffer.concat(output).toString()]);
  }
}
await Promise.all(Array.from({ length: AT_ONCE }, worker));

for (const [name, output] of failures) console.error(`\n[check] ---- ${name}\n${output}`);
if (!existsSync("tests/private-names.txt")) console.log("[check] note: no tests/private-names.txt here, so nothing looked for private names (CLAUDE.md, rule 1)");
const seconds = Math.round((Date.now() - started) / 1000);
console.log(`[check] ${failures.length === 0 ? "passed" : `${failures.length} failed`}, ${steps.length} steps in ${seconds} s, ${AT_ONCE} at once on ${CORES} cores`);
process.exit(failures.length === 0 ? 0 : 1);
