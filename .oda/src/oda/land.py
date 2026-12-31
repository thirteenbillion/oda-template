"""Land a chat-saved analysis on the default branch (the ODA analyses workflow's last job).

A Claude Code on the web session pushes to its own branch, so its analysis runs there and record
commits the results there. This copies that analysis's files (its run.py and anything beside it)
and this run's results folder onto the default branch, so later chats, schedules and collaborators
find them without the person merging anything. It runs no user code, touches nothing outside
analyses/<name>/, never removes a file, and never fails the run: if the default branch refuses the
push (a protected branch), the results stay on the session branch and a warning says so.
Standard library only.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys

NAME = re.compile(r"^analyses/[A-Za-z0-9._-]+$")
BOT = ["-c", "user.name=github-actions[bot]",
       "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"]


def git(*args, check=True):
    return subprocess.run(["git", *BOT, *args], capture_output=True, text=True, check=check)


def to_land(branch: str, folder: str, run_id: str) -> list[str]:
    """Files under folder on the branch: everything but results/, plus this run's results."""
    names = git("ls-tree", "-r", "--name-only", f"origin/{branch}", "--", folder + "/").stdout.split()
    mine = re.compile(re.escape(folder) + r"/results/[^/]+_" + re.escape(run_id) + r"(_[0-9]+)?/")
    results = folder + "/results/"
    return [n for n in names if not n.startswith(results) or mine.match(n)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    for a in ("--branch", "--default", "--analysis", "--run-id"):
        ap.add_argument(a, required=True)
    ap.add_argument("--project", default=".")
    a = ap.parse_args(argv)
    name = a.analysis.rstrip("/")
    if not NAME.match(name) or name.split("/")[1] in (".", ".."):
        print(f"::error title=ODA::not an analysis folder: {a.analysis!r}. Expected: analyses/<name>.")
        return 2
    if a.branch == a.default:
        print(f"The run was on {a.default} already: nothing to land.")
        return 0
    prefix = "" if a.project in ("", ".") else a.project.strip("/") + "/"
    folder = prefix + name
    git("fetch", "-q", "origin", a.branch, a.default)
    files = to_land(a.branch, folder, a.run_id)
    if not any("/results/" in f for f in files):
        print(f"Run {a.run_id} committed no results folder to {a.branch}: nothing to land.")
        return 0
    msg = f"oda: run {a.run_id}'s {folder} from {a.branch}"
    for i in range(1, 6):
        git("checkout", "-q", "--detach", f"origin/{a.default}")
        git("checkout", f"origin/{a.branch}", "--", *files)
        if git("diff", "--cached", "--quiet", check=False).returncode == 0:
            print(f"{folder} is already on {a.default} as it ran: nothing to land.")
            return 0
        git("commit", "-q", "-m", msg)
        if git("push", "-q", "origin", f"HEAD:{a.default}", check=False).returncode == 0:
            print(f"Landed {len(files)} file(s) of {folder} on {a.default}.")
            return 0
        if i < 5:
            git("fetch", "-q", "origin", a.default)
    print(f"::warning title=ODA::Could not put {folder} on {a.default} (the branch may be protected). "
          f"The analysis and its results are on {a.branch}: merge it to keep them on {a.default}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
