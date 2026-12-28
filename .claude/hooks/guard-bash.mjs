#!/usr/bin/env node
// PreToolUse guard for shell commands (Bash and PowerShell tools).
//
// Blocks the handful of git/gh actions this repo never allows an agent to take:
//   - bypassing commit hooks (--no-verify, LEFTHOOK=0)
//   - force-pushing
//   - pushing directly to the trunk or another branch of `refusedPushTargets`
//   - merging a PR whose checks are not all green, or with --admin / --auto
//
// For the agents in `readOnlyAgents` (or with --read-only) it instead allows only an
// explicit list of read-only programs.
//
// The names come from guard.config.json beside this file. A missing or unreadable file,
// a missing key or one of the wrong type falls back to the built-in values below, so a
// damaged file never makes the hook weaker than they are.
//
// Exit 0 = allow, exit 2 = block (stderr is shown to the model).
//
// Every command is checked twice, and either check can refuse it:
//   1. as text split at the separators, with quoted strings and heredoc bodies blanked;
//   2. as the shell reads it: quotes resolved, and the commands inside a subshell, a
//      command substitution and `bash -c "..."` followed as well.
// Neither looks at a commit message or at any other text that the shell does not run.
//
// This is a guard against mistakes, not a sandbox: a script file, an alias or a heredoc
// piped into a shell is not read. The GitHub ruleset on the trunk is the server-side
// backstop.

import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

function block(reason) {
  process.stderr.write(`Blocked by .claude/hooks/guard-bash.mjs: ${reason}\n`);
  process.exit(2);
}

// A hook that crashes exits 1, and Claude Code goes ahead on every exit code but 2. So
// an error this file does not expect blocks. Unreadable input is the one exception
// (below): it exits 0.
process.on("uncaughtException", (err) => {
  block(`the hook failed (${err?.message ?? err}). Report this; the command was not checked.`);
});

/** guard.config.json, or an empty object when it is missing or is not a JSON object. */
function loadConfig() {
  try {
    // Beside this file, never by way of the environment or the working directory.
    const file = path.join(path.dirname(fileURLToPath(import.meta.url)), "guard.config.json");
    const parsed = JSON.parse(readFileSync(file, "utf8"));
    return parsed !== null && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
  } catch {
    return {};
  }
}

/** A usable name or glob. One with a space around it would match nothing, so it is not. */
const isText = (v) => typeof v === "string" && v !== "" && v === v.trim();

/** `value` when it is a list of names; otherwise `builtIn` plus any name it does hold. */
function names(value, builtIn) {
  if (Array.isArray(value) && value.every(isText)) return value;
  return [...builtIn, ...[value].flat().filter(isText)];
}

const config = loadConfig();
const TRUNK = isText(config.trunk) ? config.trunk : "main";
// The trunk is refused even when the list leaves it out.
const REFUSED = [TRUNK, ...names(config.refusedPushTargets, ["master", "main"])];
// Agents whose shell access is read-only. `agent_type` is set on hook input when
// the call comes from inside a subagent.
const READ_ONLY_AGENTS = names(config.readOnlyAgents, ["code-reviewer"]);

let input;
try {
  input = JSON.parse(readFileSync(0, "utf8"));
} catch {
  // Not a hook invocation we understand; never block on our own parse failure.
  process.exit(0);
}

const command = input?.tool_input?.command;
if (typeof command !== "string" || command.trim() === "") process.exit(0);

const readOnlyMode =
  process.argv.includes("--read-only") || READ_ONLY_AGENTS.includes(input.agent_type);

// The directory the command starts in: the shell's working directory (which may be
// a linked worktree under .claude/worktrees/), not necessarily CLAUDE_PROJECT_DIR.
const startDir = path.resolve(input.cwd || process.env.CLAUDE_PROJECT_DIR || process.cwd());

// Contents of the quoted strings blanked out by skeleton(), in order of appearance,
// so a quoted `cd "<dir>"` or `git -C "<dir>"` can still be followed.
const quoted = [];

/** Remove heredoc bodies and quoted strings so only the command skeleton is matched. */
function skeleton(cmd) {
  return cmd
    .replace(/<<-?\s*(['"]?)(\w+)\1[\s\S]*?\n\s*\2\b/g, " ")
    .replace(/'([^']*)'|"((?:[^"\\]|\\.)*)"/g, (_, single, double) => {
      // Inside double quotes a backslash escapes only $ ` " \ (so C:\Users survives).
      quoted.push(single ?? double.replace(/\\([$`"\\])/g, "$1"));
      return single !== undefined ? " '' " : ' "" ';
    });
}

const stripped = skeleton(command);
// A lone `&` (run in background) separates commands too; `2>&1` and `&>` do not.
const segments = stripped
  .split(/&&|\|\||(?<![>&])&(?![>&])|[;|\n]/)
  .map((s) => s.trim())
  .filter(Boolean);

/**
 * Read `text` the way the shell does. `items` holds the commands in the order they run: a
 * command is `{ words, redirects }`, and the commands of a subshell or a substitution are
 * `{ group }`, placed before the command they are part of. A word is `{ text, raw }`: with
 * its quotes resolved, and as written. `substituted` says whether there is any command
 * substitution. In PowerShell the escape character is the backtick, not the backslash.
 */
function parseShell(text, powershell) {
  const escapeChar = powershell ? "`" : "\\";
  const heredocs = []; // delimiters whose bodies start after the next newline
  let substituted = false;
  let i = 0;

  /** The match of the sticky `pattern` at this position, stepped over, or null. */
  function take(pattern) {
    pattern.lastIndex = i;
    const found = pattern.exec(text);
    if (found) i += found[0].length;
    return found;
  }
  /** Step over an escaped line end, which joins two lines and leaves no character. */
  const joinLines = () => text[i] === escapeChar && take(/.\r?\n/y) !== null;

  function skipHeredocs() {
    for (const delimiter of heredocs.splice(0)) {
      const literal = delimiter.replace(/[^\w]/g, "\\$&");
      const last = new RegExp(`^[ \\t]*${literal}(?=[ \\t\\r]*(?:\\)|$))`, "gm");
      last.lastIndex = i;
      const found = last.exec(text);
      if (found) i = found.index + found[0].length;
    }
  }

  /** From `$(` or a backtick to its end. Returns the source; the commands go to `items`. */
  function substitution(items) {
    const start = i;
    const close = text[i] === "`" ? "`" : ")";
    i += close === ")" ? 2 : 1;
    substituted = true;
    items.push({ group: list(close) });
    return text.slice(start, i);
  }
  const atSubstitution = () => text.startsWith("$(", i) || (text[i] === "`" && !powershell);

  function doubleQuoted(items) {
    let value = "";
    i++;
    while (i < text.length && text[i] !== '"') {
      if (joinLines()) continue;
      const next = text[i + 1] ?? "";
      if (text[i] === escapeChar && (powershell || /[$`"\\]/.test(next))) {
        value += next;
        i += 2;
      } else if (atSubstitution()) value += substitution(items);
      else value += text[i++];
    }
    i++;
    return value;
  }

  function word(close, items) {
    let raw = "";
    let value = "";
    while (i < text.length && text[i] !== close && !/[\s;|&()<>]/.test(text[i])) {
      if (joinLines()) continue;
      const start = i;
      const next = text[i + 1] ?? "";
      // $'it\'s' of bash, where a backslash escapes; @'...'@ and @"..."@ of PowerShell.
      const literal = powershell
        ? take(/@(['"])\r?\n(?:([\s\S]*?)\r?\n)?\1@/y)
        : take(/\$(')((?:[^'\\]|\\[\s\S])*)'/y);
      if (literal) value += (literal[2] ?? "").replace(/\\(['"\\])/g, "$1");
      else if (text[i] === "'") {
        const end = text.indexOf("'", i + 1);
        value += text.slice(i + 1, end === -1 ? undefined : end);
        i = end === -1 ? text.length : end + 1;
      } else if (text[i] === '"') value += doubleQuoted(items);
      else if (text[i] === escapeChar && (powershell || /[^\w.:/]/.test(next))) {
        // In bash it is kept before a letter: a Windows path is more likely than an escape.
        value += next;
        i += 2;
      } else if (atSubstitution()) value += substitution(items);
      else value += text[i++];
      raw += text.slice(start, i);
    }
    return { text: value, raw };
  }

  /** The commands up to `close`, or up to the end of the text. */
  function list(close) {
    const items = [];
    let words = [];
    let redirects = [];
    const endCommand = () => {
      if (words.length > 0 || redirects.length > 0) items.push({ words, redirects });
      words = [];
      redirects = [];
    };
    while (i < text.length) {
      if (joinLines()) continue;
      const redirect = take(/(\d*|&)(<<<|<<-?|>>|>\||>&|<&|<>|>|<)/y);
      if (redirect) {
        const [, fd, op] = redirect;
        if (text[i] === "(" && !fd && /^[<>]$/.test(op)) {
          i++;
          items.push({ group: list(")") });
          continue;
        }
        while (text[i] === " " || text[i] === "\t") i++;
        const target = word(close, items).text;
        if (!/^<<-?$/.test(op)) redirects.push({ fd, op, target });
        else if (target !== "") heredocs.push(target.replaceAll("\\", "")); // also <<\EOF
      } else if (text[i] === close) {
        i++;
        break;
      } else if (text[i] === "\n") {
        i++;
        endCommand();
        skipHeredocs();
      } else if (/\s/.test(text[i])) i++;
      else if (text[i] === "#") while (i < text.length && text[i] !== "\n") i++;
      else if (text[i] === "(") {
        i++;
        endCommand();
        items.push({ group: list(")") });
      } else if (/[;|&)]/.test(text[i])) {
        i++;
        endCommand();
      } else words.push(word(close, items));
    }
    endCommand();
    return items;
  }

  const items = list(undefined);
  return { items, substituted };
}

/** `words` without each option that `takesValue` matches and the one word after it. */
function withoutValues(words, takesValue) {
  const kept = [];
  for (let i = 0; i < words.length; i++) {
    if (takesValue.test(words[i].raw)) i++;
    else kept.push(words[i]);
  }
  return kept;
}

const parsed = parseShell(command, input.tool_name === "PowerShell");

// git (and gh, which shells out to git) refuses to run in a checkout owned by a
// different OS account. A linked worktree needs both its own directory and the main
// checkout's .git trusted, so trust any directory for the hook's own read-only
// queries only, without touching the user's git configuration.
const trustedEnv = {
  ...process.env,
  GIT_CONFIG_COUNT: "1",
  GIT_CONFIG_KEY_0: "safe.directory",
  GIT_CONFIG_VALUE_0: "*",
};

const answers = new Map(); // both checks ask the same questions; the second one is free

function run(file, args, cwd) {
  const key = JSON.stringify([file, args, cwd]);
  if (!answers.has(key)) answers.set(key, runOnce(file, args, cwd));
  return answers.get(key);
}

function runOnce(file, args, cwd) {
  try {
    return {
      code: 0,
      out: execFileSync(file, args, {
        cwd,
        env: trustedEnv,
        encoding: "utf8",
        stdio: ["ignore", "pipe", "pipe"],
        timeout: 20_000,
      }).trim(),
    };
  } catch (err) {
    // No exit status means the program never ran (missing directory, gh not installed).
    if (typeof err.status !== "number") {
      return { code: 1, spawnError: true, out: `${err.code ?? ""} ${err.message ?? ""}`.trim() };
    }
    return { code: err.status, out: `${err.stdout ?? ""}${err.stderr ?? ""}` };
  }
}

/**
 * Resolve a directory argument against `base`. On Windows, Git Bash spells drive
 * paths as /d/Projects/..., which Node would read as \d\Projects on the current drive.
 */
function resolveDir(base, arg) {
  const native = process.platform === "win32" ? arg.replace(/^\/([a-zA-Z])(\/|$)/, "$1:/") : arg;
  return path.resolve(base, native);
}

// ---------------------------------------------------------------------------
// Read-only mode (code-reviewer)
// ---------------------------------------------------------------------------

if (readOnlyMode) {
  const plain = new Set([
    "cd",
    "ls",
    "cat",
    "head",
    "tail",
    "wc",
    "grep",
    "rg",
    "sort",
    "uniq",
    "echo",
    "pwd",
    "cut",
    "tr",
    "jq",
    "awk",
    "sed",
    "find",
  ]);
  // Flags that turn an otherwise read-only program into one that writes or executes.
  // A short flag may stand behind others that take no value (`-ni`); GNU accepts a long one
  // cut short (`--in`).
  const unsafeFlags = {
    sed: /^(-[bnErsuz]*i|--i)/,
    sort: /^(-[bcCdfghimMnrRsuVz]*o|--o)/,
    find: /^-(delete|exec|execdir|ok|fprint|fls)/,
  };
  const gitOk = new Set([
    "diff",
    "log",
    "show",
    "status",
    "rev-parse",
    "ls-files",
    "ls-tree",
    "merge-base",
    "cat-file",
    "blame",
    "grep",
    "shortlog",
    "describe",
    "fetch",
  ]);
  const ghOk = [/^pr\s+(view|diff|checks|list|status)\b/, /^run\s+(view|list)\b/, /^repo\s+view\b/];

  // Discarding or merging stderr is harmless; any other redirection can write a file.
  const withoutStderr = stripped.replace(/2>&1|2>\s*\/dev\/null/g, " ");
  if (/[<>]|\$\(|`/.test(withoutStderr)) {
    block("the reviewer is read-only: no redirection or command substitution.");
  }

  /** Refuse the command unless it is on the allow-list. */
  function checkReadOnly(tokens) {
    const prog = tokens[0];
    if (plain.has(prog)) {
      const bad = unsafeFlags[prog] && tokens.slice(1).find((t) => unsafeFlags[prog].test(t));
      if (bad) block(`the reviewer is read-only: "${prog} ${bad}" can modify files.`);
      return;
    }
    if (prog === "git") {
      const sub = gitSubcommand(tokens);
      // `git grep` has no --output; there it is text to look for.
      const bad = sub !== "grep" && tokens.find((t) => /^--output(=|$)/.test(t));
      if (bad) block(`the reviewer is read-only: "git ${sub} ${bad}" can modify files.`);
      if (sub && gitOk.has(sub)) return;
      block(`the reviewer may only run read-only git commands (got "git ${sub ?? ""}").`);
    }
    if (prog === "gh") {
      const rest = tokens.slice(1).join(" ");
      if (ghOk.some((re) => re.test(rest))) return;
      // `gh api` defaults to GET; it writes only when given a method or fields.
      const writesViaApi = tokens.some((t) =>
        /^(-X|--method|-f|-F|--field|--raw-field|--input)/.test(t),
      );
      if (tokens[1] === "api" && !writesViaApi) return;
      block(`the reviewer may only run read-only gh commands (got "gh ${rest}").`);
    }
    block(
      `the reviewer is read-only; "${prog}" is not on its allow-list. Report the finding instead.`,
    );
  }

  // Where a slash starts a regular expression and is no division. Whether one may follow an
  // operator is not settled by the text alone, so awkWrites reads a program in each of these
  // ways. The last takes every slash that follows no name, number, string or closing bracket.
  const awkRegexAfter = [
    /(?<=(?:^|[{}(,;!~&|\n]|\bprintf?\b)\s*)\/(?:[^/\\\n]|\\.)*\//,
    /(?<=(?:^|[{}(,;!~&|=?:\n]|\b(?:printf?|case)\b)\s*)\/(?:[^/\\\n]|\\.)*\//,
    /(?<=(?:^|[^\w\s)\]$".]|\b(?:printf?|case|return|else|do|in)\b)\s*)\/(?:[^/\\\n]|\\.)*\//,
  ];

  /** Whether an awk program runs a command, or sends the output of a print somewhere. */
  function awkWrites(program) {
    // A statement goes on behind a backslash at the end of a line, and behind a comma or an
    // operator there, with or without a comment.
    const joined = program
      .replace(/\\\r?\n/g, " ")
      .replace(/(,|&&|\|\||[?:])[ \t]*(?:#[^\n]*)?\r?\n/g, "$1 ");
    return awkRegexAfter.some(
      (regex) => awkWritesRead(program, regex) || awkWritesRead(joined, regex),
    );
  }

  function awkWritesRead(program, regex) {
    // Strings and regular expressions first, then what is in parentheses: `print ($1 > 5)`
    // compares, `print $1 > 5` writes a file. Printing to the terminal is harmless.
    const literals = new RegExp(`"(?:[^"\\\\]|\\\\.)*"|${regex.source}`, "g");
    // gawk: a function called by the name in a variable, and a directive that brings in a
    // library or another file, do what the program's text does not show.
    const directive = /@\s*(?:(?:load|include|nsinclude)\s*"|[A-Za-z_][\w:]*\s*\()/;
    if (directive.test(program.replace(literals, '""'))) return true;
    let code = program
      .replace(literals, (literal) => (/^"\/dev\/std(err|out)"$/.test(literal) ? "@" : '""'))
      .replace(/>\s*@(?=\s*(?:[;}\n]|$))/g, "");
    if (/\bsystem\s*\(|\|&?\s*getline\b/.test(code)) return true;
    for (let before = ""; before !== code; ) {
      before = code;
      code = code.replace(/\([^()]*\)/g, " ");
    }
    // A print statement stands inside braces; the value of -v or -F has none.
    return code.includes("{") && /\bprintf?\b[^;}\n]*?(?:>(?!=)|(?<!\|)\|(?!\|))/.test(code);
  }

  /** Whether awk is told to read its program from standard input, where it cannot be read here. */
  function awkProgramOnInput(texts) {
    const input = /^\/(?:dev\/(?:stdin|fd\/0)|proc\/self\/fd\/0)$/;
    return texts.some((text, i) => {
      // `-W name=value` is gawk's older spelling of `--name=value`.
      const apart = text === "-W";
      const word = apart ? `--${texts[i + 1] ?? ""}` : text.replace(/^-W(?=.)/, "--");
      // -f and -E, alone or after other letters, and the long names, which gawk takes shortened.
      const program =
        /^-[A-Za-z]*[fE](.+)?$/.exec(word) ??
        /^--(?:file|fil|fi|exec|exe|ex|e)(?:=(.+))?$/.exec(word);
      // A library is read as a program too. One named "-" is a file of that name.
      const library =
        /^-[A-Za-z]*i(.+)?$/.exec(word) ??
        /^--(?:include|includ|inclu|incl|inc|in|i)(?:=(.+))?$/.exec(word);
      const option = program ?? library;
      if (option === null) return false;
      const value = option[1] ?? texts[i + (apart ? 2 : 1)] ?? "";
      return (program !== null && value === "-") || input.test(path.posix.normalize(value));
    });
  }

  for (const seg of segments) {
    checkReadOnly(
      seg
        .replace(/2>&1|2>\s*\/dev\/null/g, " ")
        .trim()
        .split(/\s+/),
    );
  }

  // The same as the shell reads it: a substitution inside double quotes runs, and the rest
  // of a line that starts a heredoc counts too.
  const harmless = ({ fd, op, target }) =>
    fd === "2" && ((op === ">&" && target === "1") || (op === ">" && target === "/dev/null"));
  if (parsed.substituted) {
    block(
      "the reviewer is read-only: no redirection or command substitution, also not inside double quotes.",
    );
  }
  for (const { group, words = [], redirects = [] } of parsed.items) {
    if (group) block("the reviewer is read-only: no subshell. Run its commands on their own.");
    if (!redirects.every(harmless)) {
      block("the reviewer is read-only: no redirection or command substitution.");
    }
    if (words.length === 0) continue;
    // A word that starts with a quote is taken for text to look for, not for an option. The
    // programs of `unsafeFlags` look for none that starts with a hyphen.
    const literal = !Object.hasOwn(unsafeFlags, words[0].text);
    checkReadOnly(words.map((w) => (literal && /^\$?['"]/.test(w.raw) ? '""' : w.text)));
    // Every word is looked at, in whatever way the option before it is spelled.
    if (words[0].text === "awk" && words.some((w) => awkWrites(w.text))) {
      block("the reviewer is read-only: this awk program can write files or run commands.");
    }
    if (words[0].text === "awk" && awkProgramOnInput(words.map((w) => w.text))) {
      block(
        "the reviewer is read-only: an awk program that comes on standard input cannot be checked. Give it as an argument.",
      );
    }
  }
  process.exit(0);
}

// ---------------------------------------------------------------------------
// Default mode (every agent and the main session)
// ---------------------------------------------------------------------------

/** First non-option token after `git`, skipping global options such as -c k=v and -C dir. */
function gitSubcommand(tokens) {
  let i = tokens.indexOf("git") + 1;
  while (i < tokens.length) {
    const t = tokens[i];
    if (t === "-c" || t === "-C" || t === "--git-dir" || t === "--work-tree") i += 2;
    else if (t.startsWith("-")) i += 1;
    else return t;
  }
  return undefined;
}

/**
 * The branch a refspec writes to. git takes `refs/heads/x` and `heads/x` for `x`.
 */
const targetBranch = (refspec) =>
  refspec
    .split(":")
    .pop()
    .replace(/^(refs\/)?heads\//, "");

/** A path argument as written, with a quoted-string placeholder replaced by its contents. */
function unquote(token, placeholderIndex) {
  return token === "''" || token === '""' ? quoted[placeholderIndex] : token;
}

const refuseLefthookOff = () =>
  block("LEFTHOOK=0 disables the commit hooks. Fix what the hook reports instead.");
if (/\bLEFTHOOK=(0|false)\b/.test(stripped)) refuseLefthookOff();

// The directory each segment runs in, following `cd <dir>` (and `pushd`,
// `Set-Location`) so that `cd .claude/worktrees/x && git push` asks the worktree,
// not the main checkout, which branch is checked out. `null` once a directory change
// cannot be followed (`popd`, `cd -`, `cd ~`, bare `cd`): a bare `git push` is then
// blocked rather than checked against a directory the shell may no longer be in.
let dir = startDir;
let placeholdersSeen = 0;

/** `arg` resolved against `base`, or null when it is relative and `base` is unknown. */
const resolveFrom = (base, arg) =>
  base === null && !path.isAbsolute(arg) && !/^\/[a-zA-Z](\/|$)/.test(arg)
    ? null
    : resolveDir(base ?? startDir, arg);

/** The directory after `tokens` has run in `from`. `valueAt(i)` is token i unquoted. */
function directoryAfter(tokens, valueAt, from) {
  if (/^(cd|pushd|chdir|set-location|sl|push-location)$/i.test(tokens[0])) {
    const argIdx = tokens.findIndex((t, i) => i > 0 && !t.startsWith("-"));
    const target = argIdx === -1 ? undefined : valueAt(argIdx);
    return target && !/^[~-]/.test(target) ? resolveFrom(from, target) : null;
  }
  return /^(popd|pop-location)$/i.test(tokens[0]) ? null : from;
}

/** The branch checked out where a git command runs: `{ code: 0, out }`, or another code. */
function currentBranch(tokens, valueAt, from) {
  // `git -C a -C b push` runs in a/b, relative to the current directory.
  let gitDir = from;
  const sub = gitSubcommand(tokens);
  for (let i = tokens.indexOf("git") + 1; i < tokens.length && tokens[i] !== sub; i++) {
    if (tokens[i] === "-C" && i + 1 < tokens.length) {
      gitDir = resolveFrom(gitDir, valueAt(i + 1));
      i++;
    } else if (["-c", "--git-dir", "--work-tree"].includes(tokens[i])) i++;
  }
  return gitDir === null ? { code: 1 } : run("git", ["rev-parse", "--abbrev-ref", "HEAD"], gitDir);
}

const refuseOnTrunk = (branch) =>
  block(
    `you are on the trunk (${branch}); direct pushes to it are not allowed. Create a feature branch first.`,
  );

function checkGit(tokens, valueAt, from) {
  if (!tokens.includes("git")) return;
  const sub = gitSubcommand(tokens);
  const args = tokens.slice(tokens.indexOf(sub ?? "git") + 1);

  if (
    args.includes("--no-verify") ||
    (sub === "commit" && args.some((a) => /^-[a-zA-Z]*n[a-zA-Z]*$/.test(a)))
  ) {
    block("--no-verify skips the lefthook checks. Fix what the hook reports instead.");
  }
  if (sub !== "push") return;

  // -f may be clustered with other short flags, e.g. `git push -fu origin x`.
  if (args.some((a) => a === "--force" || /^-[a-zA-Z]*f[a-zA-Z]*$/.test(a) || /^\+/.test(a))) {
    block(
      "force-push is not allowed. Use --force-with-lease on your own feature branch if a rebase requires it.",
    );
  }
  const everyBranch = args.find((a) => ["--all", "--branches", "--mirror"].includes(a));
  if (everyBranch) {
    block(
      `git push ${everyBranch} pushes every branch, ${TRUNK} included. Push your feature branch by name.`,
    );
  }
  const positional = args.filter((a) => !a.startsWith("-") && a !== "''" && a !== '""');
  const refspecs = positional.slice(1); // positional[0] is the remote
  const targets = refspecs.flatMap((r) => [r.split(":").pop(), targetBranch(r)]);
  const refused = targets.find((t) => REFUSED.includes(t));
  if (refused) {
    block(
      `direct pushes to ${refused} are not allowed. Push a feature branch and open a PR to ${TRUNK}.`,
    );
  }
  if (refspecs.length === 0 && !args.includes("--tags")) {
    const head = currentBranch(tokens, valueAt, from);
    if (head.code !== 0) {
      block(
        "could not determine the current branch. Name the branch explicitly: git push -u origin <branch>.",
      );
    }
    if (REFUSED.includes(head.out)) refuseOnTrunk(head.out);
  }
}

/** `gh pr merge` with these arguments: never past the checks. `repo` is passed on to gh. */
function checkMerge(args, pr, repo, from) {
  if (args.includes("--admin")) block("gh pr merge --admin bypasses the branch rules.");
  if (args.includes("--auto"))
    block("auto-merge is not enabled by agents. Merge once the checks are green.");
  const checks = run("gh", ["pr", "checks", ...(pr ? [pr] : []), ...repo], from ?? startDir);
  if (checks.spawnError) {
    block(`could not run gh pr checks to confirm the PR is green (${checks.out}).`);
  }
  if (checks.code !== 0) {
    block(
      `PR checks are not all green (gh pr checks exited ${checks.code}). Merge is allowed only when every check passes.\n${checks.out}`,
    );
  }
}

// First check: the text, split at the separators.
for (const seg of segments) {
  const tokens = seg.split(/\s+/);
  const firstPlaceholder = placeholdersSeen;
  const placeholderAt = (i) =>
    firstPlaceholder + tokens.slice(0, i).filter((t) => t === "''" || t === '""').length;
  placeholdersSeen = placeholderAt(tokens.length);
  const valueAt = (i) => unquote(tokens[i], placeholderAt(i));

  // Track the directory, then fall through: `cd x & git push --force` is still one
  // segment's worth of checks if the separator is missed.
  dir = directoryAfter(tokens, valueAt, dir);
  checkGit(tokens, valueAt, dir);

  if (tokens[0] === "gh" && /^pr\s+merge\b/.test(tokens.slice(1).join(" "))) {
    const args = tokens.slice(3);
    // Check the same repository the merge targets: pass -R/--repo through.
    const repoIdx = args.findIndex((a) => a === "-R" || a === "--repo");
    const repoArg = args.find((a) => /^--repo=/.test(a));
    const repoValueIdx = repoIdx !== -1 && repoIdx + 1 < args.length ? repoIdx + 1 : -1;
    const repo =
      repoValueIdx !== -1 ? ["--repo", valueAt(repoValueIdx + 3)] : repoArg ? [repoArg] : [];
    const pr = args.find(
      (a, i) => !a.startsWith("-") && a !== "''" && a !== '""' && i !== repoValueIdx,
    );
    checkMerge(args, pr, repo, dir);
  }
}

// ---------------------------------------------------------------------------
// Second check: the commands as the shell reads them
// ---------------------------------------------------------------------------

const isQuoted = (word) => /['"]/.test(word.raw);

/** Where the program's name stands, behind `A=b`, `env`, `then`, `timeout 5` and the like. */
function programIndex(words) {
  const before =
    /^(\{|!|if|then|elif|else|while|until|do|time|env|sudo|command|exec|nohup|timeout)$/;
  let prefixed = false;
  const at = words.findIndex((w) => {
    if (before.test(w.raw)) prefixed = true;
    else return !(/^\w+=/.test(w.raw) || (prefixed && /^(-.*|\d+[smhd]?)$/.test(w.raw)));
    return false;
  });
  return at === -1 ? words.length : at;
}

/** The text a shell is given to run (`bash -c "..."`, `eval ...`), or undefined. */
function innerScript([program, ...args]) {
  const name = program?.text.replace(/^.*[\\/]/, "").replace(/\.exe$/i, "");
  if (name === "eval") return args.map((w) => w.text).join(" ");
  if (!/^(ba|da|z|k)?sh$/.test(name ?? "")) return undefined;
  const flag = args.findIndex((w) => /^-[a-zA-Z]*c$/.test(w.text));
  const script = args.findIndex(
    // `-o` (also as `-euo`) takes a value.
    (w, i) => !/^[-+]/.test(w.text) && !/^-[a-zA-Z]*o$/.test(args[i - 1]?.text),
  );
  return flag !== -1 && script === flag + 1 ? args[script].text : undefined;
}

/** Check one command that runs in `from`; returns the directory after it. */
function checkCommand(words, from) {
  const source = words.map((w) => w.raw).join(" ");
  if (
    words.some((w) => /^(\$env:)?LEFTHOOK=(["']?)(0|false)\2$/.test(w.raw)) ||
    /^\$env:LEFTHOOK\s*=\s*(["']?)(0|false)\1$/i.test(source)
  ) {
    refuseLefthookOff();
  }

  const own = words.slice(programIndex(words));
  const script = innerScript(own);
  if (script !== undefined) checkItems(parseShell(script, false).items, from);
  if (own.length === 0) return from;
  const after = directoryAfter(
    own.map((w) => w.text),
    (i) => own[i].text,
    from,
  );

  // An option in quotes is left alone (it may be a commit message), except for a push,
  // where every word is an option, a remote or a branch.
  let git = words;
  let tokens = words.map((w) => (isQuoted(w) ? '""' : w.text));
  if (tokens.includes("git") && gitSubcommand(tokens) === "push") {
    git = withoutValues(words, /^(-o|--push-option|--receive-pack|--exec|--repo)$/);
    tokens = git.map((w) => w.text);
  }
  const valueAt = (i) => git[i].text;
  checkGit(tokens, valueAt, after);
  if (tokens.includes("git") && gitSubcommand(tokens) === "push") {
    // `HEAD` without a destination is the current branch. Where that is unknown the push is
    // left alone: the command names what it pushes.
    const refspecs = tokens.slice(tokens.indexOf("push") + 1).filter((a) => !a.startsWith("-"));
    if (refspecs.slice(1).some((r) => r === "HEAD" || r === "@")) {
      const head = currentBranch(tokens, valueAt, after);
      if (head.code === 0 && REFUSED.includes(head.out)) refuseOnTrunk(head.out);
    }
  }

  if (/^gh(\.exe)?$/.test(own[0].text)) {
    const repoIdx = own.findIndex((w) => /^(-R|--repo)$/.test(w.raw));
    const repoArg = own.find((w) => /^--repo=/.test(w.raw))?.text.replace("--repo=", "");
    const repo = repoIdx !== -1 ? own[repoIdx + 1]?.text : repoArg;
    const [group, action, pr] = withoutValues(
      own.slice(1),
      /^(-[RbFtA]|--(repo|body|body-file|subject|author-email|match-head-commit))$/,
    ).filter((w) => !isQuoted(w) && !w.text.startsWith("-"));
    if (group?.text === "pr" && action?.text === "merge") {
      const flags = own.filter((w) => !isQuoted(w)).map((w) => w.text);
      checkMerge(flags, pr?.text, repo ? ["--repo", repo] : [], after);
    }
  }
  return after;
}

/** Check the commands in order. A subshell starts in the current directory and leaves it. */
function checkItems(items, from) {
  let current = from;
  for (const item of items) {
    if (item.group) checkItems(item.group, current);
    else current = checkCommand(item.words, current);
  }
}

checkItems(parsed.items, startDir);

process.exit(0);
