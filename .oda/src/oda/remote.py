"""Running and following runs: `oda run`, `status`, `wait`, `fetch`, through the
user's own `gh` login."""
from __future__ import annotations

import fnmatch
import json
import shutil
import time
import zipfile
from pathlib import Path

from . import tools
from .tools import ToolError

WORKFLOW = "oda-run.yml"


def say(msg=""):
    print(msg, flush=True)


def _not_registered(text: str) -> bool:
    """GitHub's answers while a just-pushed workflow is not yet registered."""
    t = text.lower()
    return ("could not find" in t or "not found on the default branch" in t
            or ("404" in t and "actions/workflows/" in t))   # nothing pushed yet


def _runs(repo: str, limit=20) -> list:
    """Recent runs of the ODA workflow. A workflow GitHub has not registered yet has none."""
    r = tools.gh("run", "list", "--repo", repo, "--workflow", WORKFLOW, "--limit", str(limit),
                 "--json", "databaseId,status,conclusion,createdAt,url,displayTitle,event,headBranch", check=False)
    if r.returncode != 0:
        if _not_registered(r.stderr + r.stdout):
            return []
        raise ToolError(f"gh run list failed: {(r.stderr or r.stdout).strip()}")
    return json.loads(r.stdout) if r.stdout.strip() else []


def _is_oda(name: str) -> bool:
    """The Run button (ODA), saved analyses (ODA analyses) and schedules (Schedule: <name>)."""
    return name in ("ODA", "ODA analyses") or name.startswith("Schedule: ")


def _all_runs(repo: str, limit=10) -> list:
    """Recent runs of every ODA workflow, newest first."""
    r = tools.gh("run", "list", "--repo", repo, "--limit", str(limit * 3), "--json",
                 "databaseId,status,conclusion,createdAt,url,displayTitle,event,headBranch,workflowName",
                 check=False)
    if r.returncode != 0:
        if _not_registered(r.stderr + r.stdout):
            return []
        raise ToolError(f"gh run list failed: {(r.stderr or r.stdout).strip()}")
    runs = json.loads(r.stdout) if r.stdout.strip() else []
    return [x for x in runs if _is_oda(x.get("workflowName", ""))][:limit]


def dispatch(repo: str, *, profile="", keep=False, dev=False, dry_run=False, ref=None, poll_s=2.0, tries=20,
             fetch="") -> dict:
    """Start the ODA workflow; return the new run's id and link."""
    before = {r["databaseId"] for r in _runs(repo)}
    args = ["workflow", "run", WORKFLOW, "--repo", repo, "-f", f"profile={profile}",
            "-f", f"dry_run={str(dry_run).lower()}", "-f", f"keep={str(keep).lower()}", "-f", f"dev={str(dev).lower()}"]
    if fetch:
        args += ["-f", f"fetch={fetch}"]     # only when asked: an older oda-run.yml has no such input
    if ref:
        args += ["--ref", ref]
    # Right after the push that first brings oda-run.yml, GitHub may not list the workflow
    # yet ("could not find any workflows"), so try for about a minute.
    for attempt in range(12):
        r = tools.gh(*args, check=False)
        if r.returncode == 0:
            break
        if attempt == 11 or not _not_registered(r.stderr + r.stdout):
            raise ToolError(f"GitHub did not start {WORKFLOW}: {(r.stderr or r.stdout).strip()}. Expected: "
                            f"{WORKFLOW} on {repo}'s default branch, which oda init pushes. Example: git push, "
                            "then  oda run --dry-run")
        time.sleep(poll_s * 2.5)
    for _ in range(tries):
        new = [r for r in _runs(repo) if r["databaseId"] not in before and r.get("event") == "workflow_dispatch"]
        if new:
            r = max(new, key=lambda x: x["databaseId"])
            say(f"Started run {r['databaseId']}: {r['url']}")
            say(f"Follow it with  oda wait {r['databaseId']}")
            return {"id": r["databaseId"], "url": r["url"]}
        time.sleep(poll_s)
    raise ToolError("the run was requested, but GitHub has not listed it yet. Expected: a new run of oda-run.yml. "
                    f"Example: oda status, in a minute, or the Actions tab of {repo}.")


def view(repo: str, run_id: int) -> dict:
    return tools.gh_json("run", "view", str(run_id), "--repo", repo, "--json", "status,conclusion,url,headBranch,jobs")


def find_record(repo: str, run_id: int, ref: str) -> dict | None:
    """The run's committed run_record.json, read from GitHub, or None."""
    tree = tools.gh_json("api", f"repos/{repo}/git/trees/{ref}?recursive=1") or {}
    paths = [t["path"] for t in tree.get("tree", []) if fnmatch.fnmatch(t["path"], f"*results/*/*_{run_id}*/run_record.json")]
    if not paths:
        return None
    raw = tools.gh("api", f"repos/{repo}/contents/{paths[0]}?ref={ref}", "-H", "Accept: application/vnd.github.raw").stdout
    try:
        return {"path": paths[0], "record": json.loads(raw)}
    except ValueError:
        return None


def describe(rec: dict) -> str:
    r = rec["record"]
    out = r["outputs"]
    lines = [f"  status: {r['status']}" + (f", exit code {r['exit_code']}" if r.get("exit_code") is not None else ""),
             f"  reproducibility: {r['reproducibility']['label']} ({r['reproducibility']['reason']})",
             f"  committed: {len(out['committed'])} file(s) in {rec['path'].rsplit('/', 1)[0]}"]
    if out.get("archive"):
        lines.append(f"  archive: {out['archive']['name']}, until {out['archive']['expires_at']}")
    for w in r.get("warnings", []):
        lines.append(f"  warning: {w['message']}")
    return "\n".join(lines)


def status(repo: str, run_id=None) -> int:
    if run_id is None:
        runs = _all_runs(repo, limit=10)
        if not runs:
            say(f"No ODA runs in {repo} yet. Start one with  oda run")
        for r in runs:
            state = r["conclusion"] or r["status"]
            say(f"{r['databaseId']}  {state:<11} {r['createdAt']}  {r['workflowName']}: {r['displayTitle']}")
        return 0
    v = view(repo, run_id)
    say(f"Run {run_id}: {v['conclusion'] or v['status']}  {v['url']}")
    for j in v.get("jobs", []):
        say(f"  {j['name']}: {j.get('conclusion') or j.get('status')}")
    if v["status"] == "completed":
        rec = find_record(repo, run_id, v["headBranch"])
        say(describe(rec) if rec else "  no run record committed (a dry run, or oda.yml had a problem)")
    return 0


def wait(repo: str, run_id: int, interval=15.0, record_tries=4) -> int:
    """Wait for the run to finish. 0 if it succeeded, 1 otherwise."""
    last = None
    while True:
        v = view(repo, run_id)
        if v["status"] != last:
            say(f"Run {run_id}: {v['status']}")
            last = v["status"]
        if v["status"] == "completed":
            break
        time.sleep(interval)
    say(f"Run {run_id} finished: {v['conclusion']}  {v['url']}")
    rec = None
    for _ in range(record_tries):
        rec = find_record(repo, run_id, v["headBranch"])
        if rec:
            break
        time.sleep(min(interval, 5))
    if rec:
        say(describe(rec))
    return 0 if v["conclusion"] == "success" else 1


def download_release(repo: str, run_id: int, out: Path) -> bool:
    """Unzip the release run-<id> (a kept run, or a fetch) into out. False if there is none."""
    tmp = Path(out).parent / f".{run_id}-download"
    shutil.rmtree(tmp, ignore_errors=True)
    r = tools.gh("release", "download", f"run-{run_id}", "--repo", repo, "-p", "*.zip", "-D", str(tmp), check=False)
    zips = sorted(tmp.glob("*.zip")) if r.returncode == 0 else []
    if not zips:
        shutil.rmtree(tmp, ignore_errors=True)
        return False
    Path(out).mkdir(parents=True, exist_ok=True)
    root = Path(out).resolve()
    for z in zips:
        with zipfile.ZipFile(z) as f:
            for name in f.namelist():
                if not (root / name).resolve().is_relative_to(root):
                    raise ToolError(f"the release run-{run_id} holds {name!r}, which points outside {out}; nothing more was unpacked.")
            f.extractall(root)
    shutil.rmtree(tmp, ignore_errors=True)
    return True


def fetch(repo: str, run_id: int, dest="oda-runs") -> Path:
    """Download the run's files into a short folder: oda-runs/<run id>. A kept run or a fetch has
    them in its release, permanently; any other run has its archive artifact until it expires."""
    out = Path(dest) / str(run_id)
    if download_release(repo, run_id, out):
        say(f"Files of run {run_id} (release run-{run_id}) in {out}.")
        return out
    tools.gh("run", "download", str(run_id), "--repo", repo, "-n", f"oda-archive-{run_id}", "-D", str(out))
    say(f"Archive of run {run_id} in {out}. Its committed results arrive with  git pull .")
    return out


def fetch_files(repo: str, patterns: str, dest="oda-runs") -> Path:
    """Fetch named files from the data folder, as they are, and unpack them here."""
    r = dispatch(repo, fetch=patterns)
    if wait(repo, r["id"]) != 0:
        raise ToolError(f"the fetch run {r['id']} did not succeed, so nothing was downloaded. Expected: patterns that "
                        f"match files in your data folder. Example: oda status {r['id']}, then the stage job's log at {r['url']}")
    out = Path(dest) / str(r["id"])
    if not download_release(repo, r["id"], out):
        raise ToolError(f"run {r['id']} succeeded but its release run-{r['id']} could not be downloaded. "
                        f"Example: the Releases page of {repo}, or  oda fetch {r['id']}  again in a minute.")
    say(f"Fetched files in {out}")
    return out
