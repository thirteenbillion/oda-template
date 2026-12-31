"""The `oda` command: validate, init, lock, library add, run, status, wait, fetch, and the
workflows' own subcommands."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .validate import validate_file


def _gh_escape(s: str) -> str:
    return s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def cmd_validate(a) -> int:
    try:
        r = validate_file(a.path)
    except FileNotFoundError:
        print(f"ERROR: there is no {a.path} here. Every ODA project has one at the top of the repo.", file=sys.stderr)
        return 2
    for p in r.problems:
        if a.format == "github":
            loc = f"file={a.path}" + (f",line={p.line}" if p.line else "")
            body = f"{p.field + ': ' if p.field else ''}{p.message} Expected: {p.expected}. Example: {p.example}"
            print(f"::{p.severity} {loc},title=oda.yml::{_gh_escape(body)}")
        else:
            print(p.render(a.path) + "\n", file=sys.stderr)
    if r.ok and a.print_config:
        print(json.dumps({"config": r.config, "default_profile": r.default_profile}, indent=2))
    if r.ok and a.format == "text":
        n = sum(p.severity == "warning" for p in r.problems)
        print(f"{a.path} is valid" + (f", with {n} warning(s)." if n else "."), file=sys.stderr)
    return 0 if r.ok else 1


def _emit(problems, path="oda.yml", fmt="github"):
    for p in problems:
        if fmt == "github":
            loc = f"file={path}" + (f",line={p.line}" if p.line else "")
            body = f"{p.field + ': ' if p.field else ''}{p.message} Expected: {p.expected}. Example: {p.example}"
            print(f"::{p.severity} {loc},title=ODA::{_gh_escape(body)}")
        else:
            print(p.render(path) + "\n", file=sys.stderr)


def _gh_out(**kv):
    target = os.environ.get("GITHUB_OUTPUT")
    lines = "".join(f"{k}={v}\n" for k, v in kv.items())
    if target:
        with open(target, "a", encoding="utf-8") as f:
            f.write(lines)
    else:
        print(lines, end="")


def _true(v: str) -> bool:
    return str(v).lower() in ("1", "true", "yes")


def cmd_plan(a) -> int:
    from datetime import datetime, timezone
    from .plan import make_plan
    p, problems = make_plan(Path(a.project), a.profile, dry_run=_true(a.dry_run), keep=_true(a.keep),
                            dev=_true(a.dev), run_id=int(a.run_id), attempt=int(a.attempt),
                            today=datetime.now(timezone.utc).strftime("%Y-%m-%d"), analysis=a.analysis or None,
                            fetch=a.fetch or None)
    _emit(problems, str(Path(a.project) / "oda.yml"), a.format)
    if p is None:
        return 1
    Path(a.write).write_text(json.dumps(p, indent=2), encoding="utf-8")
    _gh_out(python=p["python"], timeout_job=p["analyze_timeout_job"], source=p["data_source"],
            dry_run=str(p["dry_run"]).lower(), keep=str(p["keep"]).lower(), results_dir=p["results_dir"],
            profile=p["profile"], retention_days=p["config"]["outputs"]["retention_days"])
    print(f"profile {p['profile']}, data {p['data_source']}, results to {p['results_dir']}"
          + (", dry run" if p["dry_run"] else "") + (", keep" if p["keep"] else "")
          + (", fetching only: " + " ".join(p["fetch"]) if p.get("fetch") else ""))
    return 0


def cmd_prune_rules(a) -> int:
    from .select import rclone_prune_rules
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    print("\n".join(rclone_prune_rules(plan["config"]["data"]["exclude"])))
    return 0


def cmd_select_drive(a) -> int:
    from .select import select
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    listing = json.loads(Path(a.listing).read_text(encoding="utf-8"))
    d = plan["config"]["data"]
    chosen = select([i["Path"] for i in listing if not i.get("IsDir")], d["include"], d["exclude"])
    Path(a.write).write_text("".join(c + "\n" for c in chosen), encoding="utf-8")
    print(f"listed {len(listing)} file(s) on Drive; {len(chosen)} match data.include and data.exclude")
    return 0


def cmd_fetch_drive(a) -> int:
    """Stage: fetch the selected files of every folder named in DATA_FOLDER_ID, DATA_FOLDER_ID_2,
    ...: Drive folders, or with data.source rclone paths in the DATA_RCLONE_CONF remote.
    Folders and credentials come from the environment, are masked in the log, and are never printed."""
    import subprocess
    from . import folders
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    source = plan["config"]["data"]["source"]
    env = dict(os.environ)
    try:
        if source == "rclone":
            extra = folders.remote_env(os.environ.get("DATA_RCLONE_CONF", ""))
            for k, v in extra.items():
                if k != "RCLONE_CONFIG_ODA_TYPE" and len(v) >= 6:
                    print(f"::add-mask::{v}")
            env.update(extra)
            env["RCLONE_CONFIG"] = os.devnull   # nothing but the remote above, and nothing saved
            ids = folders.folder_paths(os.environ)
        else:
            ids = folders.folder_ids(os.environ)
    except folders.FolderError as e:
        print(f"::error title=ODA::{e}")
        return 1
    if not ids:
        print(f"::error title=ODA::data.source is {source}, but no folder is set. Expected: the repository secret "
              "DATA_FOLDER_ID (and DATA_FOLDER_ID_2 and so on for more folders), under Settings, Secrets and "
              "variables, Actions. Example: run oda init, which sets them for you.")
        return 1
    for fid in ids:
        if fid:
            print(f"::add-mask::{fid}")

    def rclone(args):
        return subprocess.run(["rclone", *args], check=True, capture_output=True, text=True, env=env).stdout

    try:
        folders.fetch(plan, Path(a.dest), Path(a.work), ids, rclone, source="rclone" if source == "rclone" else "drive")
    except folders.FolderError as e:
        print(f"::error title=ODA::{e}")
        return 1
    return 0


def cmd_stage_repo(a) -> int:
    import shutil
    from .select import repo_files
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    d = plan["config"]["data"]
    src, dst = Path(a.project), Path(a.dest)
    chosen = repo_files(src, d["include"], d["exclude"])
    for rel in chosen:
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src / rel, dst / rel)
    print(f"staged {len(chosen)} file(s) from the repo")
    return 0


def cmd_manifest(a) -> int:
    from .manifest import build
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    m, problems = build(Path(a.dir), plan["config"]["data"].get("expect_files"))
    m["stage_seconds"] = float(a.stage_seconds) if a.stage_seconds else None
    Path(a.write).write_text(json.dumps(m, indent=2), encoding="utf-8")
    _emit(problems, "oda.yml", a.format)
    print(f"staged {m['count']} file(s), {m['total_bytes']:,} bytes")
    return 1 if any(p.severity == "error" for p in problems) else 0


def _load(path):
    p = Path(path) if path else None
    return json.loads(p.read_text(encoding="utf-8")) if p and p.is_file() else None


def cmd_record_prepare(a) -> int:
    import pickle
    from . import record
    plan = _load(a.plan)
    report = _load(a.report) or {}
    cmdres = _load(a.command_result) or {}
    report = {**report, **{k: cmdres[k] for k in ("exit_code", "timed_out", "command_seconds") if k in cmdres}} if report or cmdres else {}
    m = _load(a.manifest)
    e = os.environ
    ctx = dict(repo=e["GITHUB_REPOSITORY"], sha=e["GITHUB_SHA"], ref=e["GITHUB_REF"], run_id=int(e["GITHUB_RUN_ID"]),
               attempt=int(e.get("GITHUB_RUN_ATTEMPT", "1")), event=e["GITHUB_EVENT_NAME"], actor=e["GITHUB_ACTOR"],
               workflow_ref=e.get("GITHUB_WORKFLOW_REF", ""), server_url=e.get("GITHUB_SERVER_URL", "https://github.com"),
               oda_version=a.oda_version, oda_commit=a.oda_commit, stage_result=a.stage_result,
               analyze_result=a.analyze_result, stage_seconds=(m or {}).get("stage_seconds"))
    prep = record.prepare(plan, m, report, Path(a.out_dir) if a.out_dir else None, Path(a.project),
                          Path(a.archive_dir), ctx, install_info=_load(a.install_info),
                          setup_info=_load(a.setup_result), new_lock=a.new_lock or None,
                          lock_moved=_true(a.lock_moved), libraries=_load(a.libraries),
                          history=a.history if a.history and Path(a.history).is_dir() else None,
                          oda_edits=record.oda_files_edited(Path(os.environ.get("GITHUB_WORKSPACE", "."))))
    Path(a.state).write_bytes(pickle.dumps(prep))
    _gh_out(status=prep.record["status"], cap_exceeded=str(prep.cap_exceeded).lower(),
            archived=len(prep.archived), committed=len(prep.committed), lock_commit=prep.lock_commit or "",
            label=prep.record["reproducibility"]["label"])
    print(f"status {prep.record['status']}: {len(prep.committed)} file(s) to commit, {len(prep.archived)} to archive")
    for w in prep.record["warnings"]:
        print(f"::warning title=ODA::{_gh_escape(w['message'])}")
    return 0


def cmd_libraries(a) -> int:
    """Stage: each private library's locked commit, or a clear error."""
    from . import libraries
    plan = _load(a.plan)
    repos = plan["config"]["run"].get("private_libraries") or []
    inst = plan.get("install") or ""
    lock = Path(a.project) / inst if inst.endswith("uv.lock") else None
    try:
        if repos and lock is None:
            raise libraries.LibraryError(
                f"run.private_libraries needs uv.lock as run.install, which records each library's exact commit; "
                f"this project installs from {inst or 'nothing'}. Expected: install: uv.lock. {libraries.EXAMPLE}")
        libs = libraries.locked_libraries(lock.read_text(encoding="utf-8") if lock and lock.is_file() else None,
                                          repos, owner=a.owner)
        libs += libraries.code_repos(plan["config"]["run"].get("code_repos") or [], owner=a.owner)
    except libraries.LibraryError as e:
        print(f"::error file={Path(a.project) / 'oda.yml'},title=ODA::{_gh_escape(str(e))}")
        return 1
    Path(a.write).write_text(json.dumps(libs, indent=2), encoding="utf-8")
    _gh_out(count=len(libs))
    for lib in libs:
        print(f"{lib['repo']} at {lib['commit']}" + (" (code)" if lib.get("kind") == "code" else ""))
    return 0


def cmd_record_finish(a) -> int:
    import pickle
    import time
    from . import record
    prep = pickle.loads(Path(a.state).read_bytes())
    archive = _load(a.archive_info)
    release = _load(a.release_info)
    rec = record.finish(prep, archive=archive, release=release, record_seconds=round(time.time() - float(a.started), 1))
    print(json.dumps({"status": rec["status"], "results_dir": rec["outputs"]["results_dir"],
                      "committed": len(rec["outputs"]["committed"]), "warnings": len(rec["warnings"])}))
    return 0


def _repo():
    from . import tools
    tools.need_login()
    return tools.repo_name()


def cmd_init(a) -> int:
    from . import project
    project.init(key=a.key or None, paste_key=a.paste_key, remote=a.remote or None,
                 push=not a.no_push, dry_run=not a.no_dry_run)
    return 0


def cmd_folder_id(a) -> int:
    """Stage: the Drive folder ID from DATA_FOLDER_ID, which may be the ID or the folder's link.
    Read from the environment and written to a file, so the value is never an argument or printed."""
    import re
    raw = os.environ.get("ODA_FOLDER_RAW", "").strip()
    m = re.search(r"/folders/([A-Za-z0-9_-]{10,})", raw) or re.fullmatch(r"([A-Za-z0-9_-]{10,})", raw)
    if not m:
        print("::error title=ODA::The secret DATA_FOLDER_ID is not a Drive folder ID or a folder link. "
              "Expected: the part of the folder's address after /folders/, or the whole address. "
              "Example: https://drive.google.com/drive/folders/1AbC...xyz")
        return 1
    Path(a.write).write_text(m.group(1), encoding="utf-8")
    return 0


def cmd_template(a) -> int:
    from . import vendor
    written = vendor.write_template(Path(a.dir))
    print(f"wrote {len(written)} file(s) into {a.dir}")
    return 0


def cmd_lock(a) -> int:
    from . import project
    project.lock()
    return 0


def cmd_library(a) -> int:
    from . import project
    project.library_add(a.repo, code=(a.cmd == "code"))
    return 0


def cmd_run(a) -> int:
    from . import remote
    repo = _repo()
    r = remote.dispatch(repo, profile=a.profile or "", keep=a.keep, dev=a.dev, dry_run=a.dry_run)
    return remote.wait(repo, r["id"]) if a.wait else 0


def _latest(repo):
    from . import remote
    runs = remote._runs(repo, limit=1)
    if not runs:
        from .tools import ToolError
        raise ToolError(f"there are no ODA runs in {repo} yet. Example: oda run")
    return runs[0]["databaseId"]


def cmd_status(a) -> int:
    from . import remote
    return remote.status(_repo(), a.run_id)


def cmd_wait(a) -> int:
    from . import remote
    repo = _repo()
    return remote.wait(repo, a.run_id or _latest(repo))


def cmd_fetch(a) -> int:
    from . import remote
    repo = _repo()
    if a.files:
        remote.fetch_files(repo, a.files)
        return 0
    remote.fetch(repo, a.run_id or _latest(repo))
    return 0


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if args[:1] == ["schedule"]:
        # oda schedule: the same code as the skill's make_schedule.py. In a repo, it writes
        # .github/workflows/schedule-<name>.yml there unless --repo asks for a link.
        from . import schedule, tools
        rest = args[1:]
        bare = "--write" in rest and (rest.index("--write") == len(rest) - 1
                                      or rest[rest.index("--write") + 1].startswith("-"))
        if ("--repo" not in rest and "--write" not in rest or bare) and not any(x in ("-h", "--help") for x in rest):
            top = tools.git("rev-parse", "--show-toplevel", check=False)
            if top.returncode == 0:
                if bare:
                    rest.insert(rest.index("--write") + 1, top.stdout.strip())
                else:
                    rest += ["--write", top.stdout.strip()]
        return schedule.main(rest)
    ap = argparse.ArgumentParser(prog="oda", description="Unattended data analysis on GitHub Actions.")
    ap.add_argument("--version", action="version", version=f"oda {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("schedule", help="run a saved analysis or a profile on a schedule (oda schedule --help)")
    v = sub.add_parser("validate", help="check oda.yml and explain any problem")
    v.add_argument("path", nargs="?", default="oda.yml")
    v.add_argument("--format", choices=["text", "github"], default="text",
                   help="github: annotations for an Actions log")
    v.add_argument("--print-config", action="store_true",
                   help="print the checked config, with defaults filled in, as JSON")
    p = sub.add_parser("init", help="put ODA into this repo, store the data key, and start a dry run")
    p.add_argument("--key", help="your service account's JSON key file (stored as the DATA_SA_KEY secret)")
    p.add_argument("--paste-key", action="store_true",
                   help="paste the key file's contents at a hidden prompt instead of giving its location")
    p.add_argument("--remote", help="read data from another storage service (OneDrive, Dropbox, Box, S3...) "
                   "through this rclone remote, made with rclone config on this computer")
    p.add_argument("--no-push", action="store_true", help="commit, but do not push or start a dry run")
    p.add_argument("--no-dry-run", action="store_true", help="push, but do not start a dry run")
    sub.add_parser("lock", help="make uv.lock current with pyproject.toml")
    p = sub.add_parser("template", help="(ODA's own) write the route-2 template repo into a folder")
    p.add_argument("dir")
    p = sub.add_parser("library", help="private libraries: oda library add you/yourlib")
    p.add_argument("action", choices=["add"])
    p.add_argument("repo", help="owner/repo of one of your own private libraries")
    p = sub.add_parser("code", help="a repo of your code that is not a package: oda code add you/scripts")
    p.add_argument("action", choices=["add"])
    p.add_argument("repo", help="owner/repo of one of your own repos")
    p = sub.add_parser("run", help="start a run on GitHub")
    p.add_argument("profile", nargs="?", default="", help="a profile from oda.yml; blank for the first")
    p.add_argument("--keep", action="store_true", help="also keep the full archive as a GitHub Release")
    p.add_argument("--dev", action="store_true", help="mark the run exploratory (results/dev/)")
    p.add_argument("--dry-run", action="store_true", help="stage the data and count the files, run nothing")
    p.add_argument("--wait", action="store_true", help="wait for it to finish")
    for name, helptext in (("status", "recent runs, or one run's jobs and record"),
                           ("wait", "wait for a run (the latest if none given) and show its record"),
                           ("fetch", "download a run's files into oda-runs/<run id>, or with --files fetch files from your data folder")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("run_id", nargs="?", type=int)
    p.add_argument("--files", default="", help='fetch these files from your data folder, as they are, into '
                   'oda-runs/<run id> (no analysis runs): patterns separated by spaces, e.g. "2026-09-15_signal/*.csv"')
    p = sub.add_parser("plan", help="(workflows) check oda.yml and plan a run")
    for x in ("--project", "--profile", "--dry-run", "--keep", "--dev", "--run-id", "--attempt", "--write", "--analysis", "--fetch"):
        p.add_argument(x, default="")
    p.add_argument("--format", choices=["text", "github"], default="github")
    p = sub.add_parser("prune-rules", help="(workflows) rclone rules that skip excluded folders")
    p.add_argument("--plan", required=True)
    p = sub.add_parser("select-drive", help="(workflows) choose staged files from an rclone listing")
    for x in ("--plan", "--listing", "--write"):
        p.add_argument(x, required=True)
    p = sub.add_parser("stage-repo", help="(workflows) stage data committed to the repo")
    for x in ("--plan", "--project", "--dest"):
        p.add_argument(x, required=True)
    p = sub.add_parser("manifest", help="(workflows) fingerprint staged files, check expect_files")
    p.add_argument("dir")
    p.add_argument("--plan", required=True)
    p.add_argument("--write", required=True)
    p.add_argument("--stage-seconds", default="")
    p.add_argument("--format", choices=["text", "github"], default="github")
    p = sub.add_parser("record-prepare", help="(workflows) choose committed and archived files")
    for x in ("--plan", "--manifest", "--report", "--command-result", "--out-dir", "--project",
              "--archive-dir", "--state", "--stage-result", "--analyze-result", "--oda-version", "--oda-commit",
              "--install-info", "--setup-result", "--new-lock", "--lock-moved", "--libraries", "--history"):
        p.add_argument(x, default="")
    p = sub.add_parser("fetch-drive", help="(workflows) stage the selected files of every data folder")
    p.add_argument("--plan", required=True)
    p.add_argument("--dest", required=True)
    p.add_argument("--work", required=True)
    p = sub.add_parser("folder-id", help="(workflows) the Drive folder ID from DATA_FOLDER_ID, a link or an ID")
    p.add_argument("--write", required=True)
    p = sub.add_parser("libraries", help="(workflows) find each private library's locked commit")
    for x in ("--plan", "--project", "--owner", "--write"):
        p.add_argument(x, required=True)
    p = sub.add_parser("record-finish", help="(workflows) write the final run record")
    for x in ("--state", "--archive-info", "--release-info", "--started"):
        p.add_argument(x, default="")
    a = ap.parse_args(argv)
    return {"validate": cmd_validate, "plan": cmd_plan, "prune-rules": cmd_prune_rules,
            "select-drive": cmd_select_drive, "stage-repo": cmd_stage_repo, "manifest": cmd_manifest,
            "record-prepare": cmd_record_prepare, "record-finish": cmd_record_finish,
            "libraries": cmd_libraries, "init": cmd_init, "lock": cmd_lock, "template": cmd_template, "folder-id": cmd_folder_id, "fetch-drive": cmd_fetch_drive, "library": cmd_library, "code": cmd_library,
            "run": cmd_run, "status": cmd_status, "wait": cmd_wait, "fetch": cmd_fetch}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
