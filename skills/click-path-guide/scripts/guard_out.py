"""Refuse an output directory that a git repository would pick up.

    python guard_out.py <dir>

Screenshots and guides can carry production data, so they are written outside any git work
tree, or to a directory that work tree ignores. Without git on PATH, any directory with a .git
above it is refused. Every builder and capture script calls check() on its --out.
"""

import os
import shutil
import subprocess
import sys


class GuardError(Exception):
    pass


def _existing(path):
    while not os.path.exists(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return path if os.path.isdir(path) else os.path.dirname(path)


def _git(git, cwd, *args):
    # Inside a git hook these name the hook's repository, whatever the folder.
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX")}
    return subprocess.run([git, "-C", cwd, *args], capture_output=True, text=True, env=env)


def _repository(folder):
    """The nearest folder at or above this one that looks like a git repository, or None."""
    while not os.path.exists(os.path.join(folder, ".git")):
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent
    return folder


def check(out):
    path = os.path.abspath(out)
    here = _existing(path)
    git = shutil.which("git")
    if not git:
        if repository := _repository(here):
            raise GuardError(f"refusing --out {path}: it is under the git repository at {repository}, "
                             "and without git on PATH its ignore rules cannot be checked")
        return path
    top = _git(git, here, "rev-parse", "--show-toplevel")
    if top.returncode != 0:
        # Usually there is no repository. But git also fails on one that belongs to another user.
        if repository := _repository(here):
            raise GuardError(f"refusing --out {path}: it is under the git repository at {repository}, "
                             f"and git cannot read that: {top.stderr.strip()}")
        return path
    # Ask about a path inside the directory: a directory-only pattern such as "/out/" cannot match
    # the bare name of a directory that does not exist yet. Not a dotfile, which a ".*" rule would
    # report ignored anywhere. Relative to `here`, because git resolves a junction in the working
    # directory to its target and then rejects an absolute path spelled through the junction.
    probe = os.path.relpath(os.path.join(path, "click-path-guard-probe"), here)
    r = _git(git, here, "check-ignore", "-q", probe)
    if r.returncode == 0:
        return path
    if r.returncode == 1:
        raise GuardError(f"refusing --out {path}: it is inside the git work tree {top.stdout.strip()} "
                         "and not ignored there. Write outside any repository, or to an ignored directory")
    raise GuardError(f"refusing --out {path}: git check-ignore failed: {r.stderr.strip()}")


def main():
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        print(f"ok: {check(sys.argv[1])}")
    except GuardError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
