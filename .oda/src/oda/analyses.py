"""The chat-to-repo bridge (route 2): which analyses a push should run.

An analysis is a folder `analyses/<name>/` with a `run.py` in it. A push that adds or changes
that `run.py` runs it once. Standard library only; it runs in a job that runs no user code.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys

NAME = re.compile(r"^[A-Za-z0-9._-]+$")
# One per push: the jobs of one workflow run share artifact names (oda-plan, oda-out, ...).
MAX_PER_PUSH = 1


def select(changed, project_dir="."):
    """(to run, skipped) from [(status, path)], paths from the repo root."""
    prefix = "" if project_dir in ("", ".") else project_dir.rstrip("/") + "/"
    run = []
    for status, path in changed:
        if status[:1] not in ("A", "M") or not path.startswith(prefix):
            continue
        parts = path[len(prefix):].split("/")
        if len(parts) == 3 and parts[0] == "analyses" and parts[2] == "run.py" and NAME.match(parts[1]) \
                and parts[1] not in (".", ".."):
            folder = f"analyses/{parts[1]}"
            if folder not in run:
                run.append(folder)
    return run[:MAX_PER_PUSH], run[MAX_PER_PUSH:]


def changed_files(before: str, after: str):
    if not before or set(before) == {"0"}:
        out = subprocess.run(["git", "diff-tree", "--no-commit-id", "--name-status", "-r", "--root", after],
                             capture_output=True, text=True, check=True).stdout
    else:
        out = subprocess.run(["git", "diff", "--name-status", before, after],
                             capture_output=True, text=True, check=True).stdout
    return [tuple(l.split("\t")[:2]) for l in out.splitlines() if "\t" in l]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    for a in ("--before", "--after", "--project"):
        ap.add_argument(a, default="")
    a = ap.parse_args(argv)
    run, skipped = select(changed_files(a.before, a.after), a.project or ".")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"list={json.dumps(run)}\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    lines = [f"Analyses to run: {', '.join(run) or 'none'}"]
    if skipped:
        lines.append(f"Not run (at most {MAX_PER_PUSH} per push; push them again to run them): {', '.join(skipped)}")
    print("\n".join(lines))
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("## ODA analyses\n\n" + "\n\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
