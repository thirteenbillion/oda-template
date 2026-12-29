"""Fetch named files from a project's data folder, as they are, into a local folder.

    python fetch_files.py --repo you/project "2026-09-15_signal/*.csv 2026-09-15_signal/notes.txt"

For Claude Code on the web, where the `oda` client may not be installed: it uses only `gh api`
(the session's own GitHub access; never a token). It starts the ODA workflow with its `fetch`
input, waits for the run, downloads the release run-<id> it makes, and unzips it into
oda-runs/<run id>/. Nothing of the project's runs, and the files never enter the repo's history.
Standard library only.
"""
import argparse
import io
import json
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

WORKFLOW = "oda-run.yml"
REPO = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")


class FetchError(RuntimeError):
    pass


def gh(*args, data=None, binary=False):
    r = subprocess.run(["gh", "api", *args], input=data, capture_output=True, text=not binary)
    if r.returncode != 0:
        err = r.stderr.decode(errors="replace") if binary else r.stderr
        raise FetchError(f"gh api {' '.join(args[:2])} failed: {err.strip()}")
    return r.stdout


def runs(repo):
    out = gh(f"repos/{repo}/actions/workflows/{WORKFLOW}/runs?event=workflow_dispatch&per_page=10")
    return json.loads(out)["workflow_runs"]


def start(repo, patterns, ref=None, poll=3.0, tries=40):
    ref = ref or json.loads(gh(f"repos/{repo}"))["default_branch"]
    before = {r["id"] for r in runs(repo)}
    body = json.dumps({"ref": ref, "inputs": {"fetch": patterns}})
    gh("-X", "POST", f"repos/{repo}/actions/workflows/{WORKFLOW}/dispatches", "--input", "-", data=body)
    for _ in range(tries):
        new = [r for r in runs(repo) if r["id"] not in before]
        if new:
            return max(new, key=lambda r: r["id"])
        time.sleep(poll)
    raise FetchError(f"the fetch was requested, but GitHub has not listed the run yet. Look at the Actions tab of {repo}.")


def wait(repo, run_id, poll=15.0):
    while True:
        r = json.loads(gh(f"repos/{repo}/actions/runs/{run_id}"))
        if r["status"] == "completed":
            return r
        time.sleep(poll)


def download(repo, run_id, dest):
    rel = json.loads(gh(f"repos/{repo}/releases/tags/run-{run_id}"))
    zips = [a for a in rel["assets"] if a["name"].endswith(".zip")]
    if not zips:
        raise FetchError(f"the release run-{run_id} has no zip attached.")
    out = Path(dest) / str(run_id)
    out.mkdir(parents=True, exist_ok=True)
    root = out.resolve()
    names = []
    for a in zips:
        blob = gh("-H", "Accept: application/octet-stream", f"repos/{repo}/releases/assets/{a['id']}", binary=True)
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            for n in z.namelist():
                if not (root / n).resolve().is_relative_to(root):
                    raise FetchError(f"the release holds {n!r}, which points outside {out}; nothing was unpacked.")
            z.extractall(root)
            names += [n for n in z.namelist() if not n.endswith("/")]
    return out, names


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", required=True, help="owner/repo of the project")
    ap.add_argument("--ref", help="branch to run on (default: the repo's default branch)")
    ap.add_argument("--dest", default="oda-runs")
    ap.add_argument("--run", type=int, help="only download the files of this finished fetch run")
    ap.add_argument("patterns", nargs="?", default="", help="file patterns in the data folder, separated by spaces")
    a = ap.parse_args(argv)
    if not REPO.match(a.repo):
        print(f"{a.repo!r} is not owner/repo. Example: you/dopamine-sensitivity", file=sys.stderr)
        return 2
    try:
        if a.run:
            run_id = a.run
        else:
            if not a.patterns.strip():
                print('Name the files to fetch. Example: "2026-09-15_signal/*.csv"', file=sys.stderr)
                return 2
            r = start(a.repo, a.patterns, a.ref)
            run_id = r["id"]
            print(f"Started fetch run {run_id}: {r['html_url']}", flush=True)
            done = wait(a.repo, run_id)
            if done["conclusion"] != "success":
                print(f"Fetch run {run_id} ended {done['conclusion']}; nothing was downloaded. "
                      f"The stage job's log says why: {done['html_url']}", file=sys.stderr)
                return 1
        out, names = download(a.repo, run_id, a.dest)
    except FetchError as e:
        print(f"fetch_files: {e}", file=sys.stderr)
        return 1
    print(f"{len(names)} file(s) in {out}:")
    for n in sorted(names):
        print(f"  {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
