"""Assemble a run's record and its committed results.

Runs in the record job, which holds the only token that can write to the repo, so it runs
nothing it received: analyze's outputs and report are data. It refuses links, never writes
outside the results folder (except the project's declared publish folders, after a successful
run, and uv.lock under lock: auto), enforces both commit caps, and checks the finished record
against run_record.v1.json.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator

from . import deps
from .globs import match_any
from .manifest import sha256_file
from .validate import load_schema

MB = 1_000_000
# Committed whether or not outputs.commit names them: every figure is versioned in the repo.
FIGURE_SUFFIXES = {".png", ".jpg", ".jpeg", ".svg", ".pdf", ".tif", ".tiff", ".eps", ".gif", ".webp"}


def is_figure(rel: str) -> bool:
    return Path(rel).suffix.lower() in FIGURE_SUFFIXES


def figure_table(rel: str, names: set) -> bool:
    """<figure>.data.csv, the numbers a figure plots, committed with that figure."""
    if not rel.endswith(".data.csv"):
        return False
    stem = rel[: -len(".data.csv")]
    return any(f"{stem}{ext}" in names for ext in FIGURE_SUFFIXES)
WARN_FILE_BYTES = 5 * MB
# Names ODA writes at the top of a run's results. A command's own file of the same name is
# archived under from-command/ instead, so neither is lost.
RESERVED = ("run_record.json", "oda-lock.txt")
INSTALL_RESULTS = ("ok", "stale_lock", "lock_missing", "install_failed", "code_failed")


@dataclass
class Prepared:
    record: dict
    results_dir: Path
    archive_dir: Path
    committed: list = field(default_factory=list)
    archived: list = field(default_factory=list)
    archive_files: list = field(default_factory=list)
    cap_exceeded: bool = False
    lock_commit: str | None = None
    published: list = field(default_factory=list)       # publish folders that received files


def status_for(stage_result: str, analyze_result: str, report) -> str:
    if "cancelled" in (stage_result, analyze_result):
        return "cancelled"
    if stage_result != "success":
        return "failed"
    if report and report.get("timed_out"):
        return "timeout"
    return "success" if analyze_result == "success" else "failed"


def _trusted_part(schema_props: dict, key: str, value, warnings: list, default):
    """A field analyze reported, kept only if it fits the schema."""
    if value is None and key in ("runner", "exit_code"):
        return None
    if Draft202012Validator(schema_props[key]).is_valid(value):
        return value
    warnings.append({"code": "analyze_report_invalid",
                     "message": f"analyze reported a {key} that does not fit the run record, so it was left out"})
    return default


def _walk_outputs(out_dir: Path, warnings: list):
    files = []
    for dirpath, dirnames, filenames in os.walk(out_dir, followlinks=False):
        for d in list(dirnames):
            if Path(dirpath, d).is_symlink():
                dirnames.remove(d)
                warnings.append({"code": "symlink_skipped", "message": f"{Path(dirpath, d).relative_to(out_dir).as_posix()} is a link and was skipped"})
        for f in filenames:
            p = Path(dirpath, f)
            rel = p.relative_to(out_dir).as_posix()
            if p.is_symlink() or not p.is_file():
                warnings.append({"code": "symlink_skipped", "message": f"{rel} is a link, not a file, and was skipped"})
                continue
            files.append((rel, p))
    return sorted(files)


def _install_info(info, warnings):
    """analyze's install.json, kept only if it is one of the shapes install.py writes."""
    if info is None:
        return None
    if (isinstance(info, dict) and info.get("result") in INSTALL_RESULTS
            and isinstance(info.get("lock_updated"), bool)):
        return {"result": info["result"], "lock_updated": info["lock_updated"]}
    warnings.append({"code": "analyze_report_invalid",
                     "message": "analyze reported an install result that does not fit, so it was left out"})
    return None


def _install_warning(result: str, install) -> dict:
    f = install or "the dependency file"
    fix = "run  oda lock  in the project (or  uv lock ) and commit uv.lock, or set  lock: auto  in oda.yml"
    msg = {"stale_lock": f"{f} is out of date with pyproject.toml, so the command did not run. To fix it, {fix}",
           "lock_missing": f"there is no {f} in the repo, so the command did not run. To fix it, {fix}",
           "install_failed": f"installing from {f} failed, so the command did not run; the analyze job's log says why",
           "code_failed": "a repo in run.code_repos could not be unpacked, so the command did not run; the analyze "
                          "job's log names it"}[result]
    return {"code": "install_failed", "message": msg}


def _setup_failed(info) -> dict | None:
    if not isinstance(info, dict) or info.get("skipped"):
        return None
    code, to = info.get("exit_code"), info.get("timed_out")
    if to is True:
        why = "was stopped at run.timeout_minutes"
    elif isinstance(code, int) and not isinstance(code, bool) and code != 0:
        why = f"exited with code {code}"
    else:
        return None
    return {"code": "setup_failed",
            "message": f"run.setup {why}, so the command did not run; the analyze job's log has its output"}


def _lock_update(plan, project_dir, new_lock, lock_moved, warnings):
    """With lock: auto, put analyze's updated uv.lock in the repo for record to commit, if it
    is a lockfile and nobody changed the lock on the branch meanwhile. Returns its path."""
    install = plan.get("install")
    no = "ODA updated uv.lock in this run but did not commit it, because "
    data = Path(new_lock).read_bytes() if new_lock and Path(new_lock).is_file() else None
    if data is None:
        warnings.append({"code": "lock_not_committed", "message": no + "the updated lock was not handed over"})
        return None
    err = deps.check_lockfile(data)
    if err:
        warnings.append({"code": "lock_not_committed", "message": no + err})
        return None
    if lock_moved:
        warnings.append({"code": "lock_not_committed",
                         "message": no + f"{install} changed on the branch while this run was going; the next run will update it"})
        return None
    dst = project_dir / install
    old = dst.read_text(encoding="utf-8") if dst.is_file() else None
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    parts = [f"{c['name']} {c['new']}" if c["old"] is None else
             f"{c['name']} removed" if c["new"] is None else f"{c['name']} {c['old']} -> {c['new']}"
             for c in deps.lock_diff(old, data.decode("utf-8"))]
    warnings.append({"code": "lock_updated",
                     "message": f"{install} was out of date, so ODA updated it and committed it with these results"
                                + (f": {'; '.join(parts)}" if parts else "")})
    return install


def _link_in(project_dir: Path, rel: str) -> str | None:
    """The first part of project_dir/rel that is a link, if any."""
    p, parts = project_dir, rel.split("/")
    for i, part in enumerate(parts):
        p = p / part
        if p.is_symlink():
            return "/".join(parts[:i + 1])
    return None


def _publish(project_dir: Path, to_publish, warnings):
    """Write a successful run's files into the project's publish folders. Never through a
    link, never deleting. Returns (published files, folders that received files)."""
    out, folders = [], set()
    refused = {f for f, _, _ in to_publish if _link_in(project_dir, f)}
    for f in sorted(refused):
        warnings.append({"code": "publish_refused",
                         "message": f"nothing was published to {f}/, because {_link_in(project_dir, f)} in the repo is a "
                                    "link, and ODA never writes through one. The files are in the archive"})
    for folder, rel, src in to_publish:
        if folder in refused:
            continue
        dst = project_dir / rel
        link = _link_in(project_dir, rel)
        if link or dst.is_dir():
            why = f"{link} in the repo is a link" if link else f"{rel} is a folder in the repo"
            warnings.append({"code": "publish_refused",
                             "message": f"{rel} was not published, because {why}. The file is in the archive"})
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        out.append({"path": rel, "size": dst.stat().st_size, "sha256": sha256_file(dst)})
        folders.add(folder)
    return sorted(out, key=lambda f: f["path"]), sorted(folders)


def oda_files_edited(repo_root) -> list:
    """ODA's own files that differ from what oda init or the template wrote, from
    .oda/MANIFEST.json: each "<path> (changed|missing|added)". Empty without a manifest."""
    root = Path(repo_root)
    m = root / ".oda" / "MANIFEST.json"
    try:
        expected = json.loads(m.read_text(encoding="utf-8"))["files"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    out = []
    for rel, sha in expected.items():
        p = root / rel
        if not p.is_file():
            out.append(f"{rel} (missing)")
        elif hashlib.sha256(p.read_bytes()).hexdigest() != sha:
            out.append(f"{rel} (changed)")
    present = [p for p in (root / ".oda" / "src").rglob("*") if p.is_file()] if (root / ".oda" / "src").is_dir() else []
    present += sorted((root / ".github" / "workflows").glob("oda-*.yml"))
    for p in present:
        rel = p.relative_to(root).as_posix()
        if "__pycache__" in p.parts or p.suffix == ".pyc":
            continue
        if rel not in expected:
            out.append(f"{rel} (added)")
    return sorted(out)


def oda_files_warning(edited) -> dict:
    shown = "; ".join(edited[:6]) + (f"; and {len(edited) - 6} more" if len(edited) > 6 else "")
    return {"code": "oda_files_edited",
            "message": f"ODA's own files differ from what oda init or the template wrote: {shown}. This run may not "
                       "have had the protections ODA describes; restore them with oda init (or by refreshing from "
                       "the template), and look at the repo's history for who changed them"}


def prepare(plan: dict, manifest, report, out_dir, project_dir, archive_dir, ctx: dict, *,
            install_info=None, setup_info=None, new_lock=None, lock_moved=False,
            libraries=None, history=None, oda_edits=None) -> Prepared:
    project_dir, archive_dir = Path(project_dir), Path(archive_dir)
    c = plan["config"]
    o = c["outputs"]
    warnings: list = []
    results_dir = project_dir / plan["results_dir"]
    if results_dir.exists():
        raise SystemExit(f"{plan['results_dir']} already exists; refusing to overwrite another run's results")
    results_dir.mkdir(parents=True)
    archive_dir.mkdir(parents=True, exist_ok=True)

    rep = report or {}
    status = status_for(ctx["stage_result"], ctx["analyze_result"], rep)
    folders = o.get("publish") or []
    committed, archived, archive_files, cap_exceeded = [], [], [], False
    published, published_to = [], []
    if out_dir is not None and Path(out_dir).is_dir():
        files = _walk_outputs(Path(out_dir), warnings)
        chosen, to_publish, figures = [], [], []
        names = {rel for rel, _ in files}
        for rel, p in files:
            folder = next((f for f in folders if rel.startswith(f + "/")), None)
            if folder:
                to_publish.append((folder, rel, p))
                if not match_any(o["archive_exclude"], rel):
                    archived.append((rel, p))
            elif rel in RESERVED:
                warnings.append({"code": "reserved_name",
                                 "message": f"the command wrote its own {rel} at the top of {{out}}; ODA uses that name, "
                                            f"so yours is in the archive as from-command/{rel}"})
                archived.append((f"from-command/{rel}", p))
            elif match_any(o["commit"], rel):
                chosen.append((rel, p))
            elif not plan.get("fetch") and (is_figure(rel) or figure_table(rel, names)):
                figures.append((rel, p))
            elif not match_any(o["archive_exclude"], rel):
                archived.append((rel, p))
        if to_publish and status != "success":
            names = ", ".join(sorted({f for f, _, _ in to_publish}))
            warnings.append({"code": "publish_skipped",
                             "message": f"nothing was published to {names}, because the run's status is {status}; "
                                        "only a successful run updates a publish folder. The files are in the archive"})
            to_publish = []
        sizes = {rel: p.stat().st_size for rel, p in chosen + [(r, p) for _, r, p in to_publish]}
        big = [rel for rel, s in sizes.items() if s > o["commit_max_file_mb"] * MB]
        total = sum(sizes.values())
        if big or total > o["commit_max_mb"] * MB:
            cap_exceeded = True
            why = (f"{', '.join(big)} {'is' if len(big) == 1 else 'are'} over commit_max_file_mb ({o['commit_max_file_mb']} MB)"
                   if big else f"the files to commit total {total / MB:.1f} MB, over commit_max_mb ({o['commit_max_mb']} MB)")
            warnings.append({"code": "commit_cap_exceeded",
                             "message": f"nothing but this record was committed{' or published' if to_publish else ''}, "
                                        f"because {why}; the files are in the archive"})
            archived = sorted(archived + chosen + figures)
            to_publish = []
            figures = []
        if figures and not cap_exceeded:
            # Figures come after the named files, and only while they fit: they never cost a named file.
            room, left = o["commit_max_mb"] * MB - total, []
            for rel, p in sorted(figures):
                size = p.stat().st_size
                if size <= o["commit_max_file_mb"] * MB and size <= room:
                    chosen.append((rel, p))
                    sizes[rel] = size
                    room -= size
                else:
                    left.append(rel)
                    archived.append((rel, p))
            if left:
                shown = ", ".join(left[:5]) + (f" and {len(left) - 5} more" if len(left) > 5 else "")
                warnings.append({"code": "figures_not_committed",
                                 "message": f"{len(left)} figure(s) did not fit under commit_max_mb ({o['commit_max_mb']} MB) "
                                            f"or commit_max_file_mb ({o['commit_max_file_mb']} MB), so they are in the archive "
                                            f"only: {shown}. Save smaller figures, or raise the caps in oda.yml"})
        if not cap_exceeded:
            for rel, p in chosen:
                if sizes[rel] > WARN_FILE_BYTES:
                    warnings.append({"code": "large_committed_file",
                                     "message": f"{rel} is {sizes[rel] / MB:.1f} MB; files this large usually belong in the archive"})
                dst = results_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, dst)
                committed.append({"path": rel, "size": sizes[rel], "sha256": sha256_file(dst)})
            published, published_to = _publish(project_dir, to_publish, warnings)
        for rel, p in archived:
            dst = archive_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, dst)
            archive_files.append({"path": rel, "size": dst.stat().st_size, "sha256": sha256_file(dst)})

    props = load_schema("run_record")["properties"]
    if oda_edits:
        warnings.append(oda_files_warning(list(oda_edits)))
    if plan.get("fetch"):
        pats = " ".join(plan["fetch"])
        if status == "success":
            msg = (f"this run only fetched the files matching {pats} and ran no analysis; the files are attached, "
                   f"as they were, to the release run-{ctx.get('run_id') or plan.get('run_id')}")
        else:
            msg = f"this run was a fetch of the files matching {pats}; it ended {status}, so no files were kept"
        warnings.append({"code": "fetch_only", "message": msg})
    if rep and rep.get("files_written") == 0:
        warnings.append({"code": "no_output_files",
                         "message": "the command wrote no files into {out}; if it made plots, save them with savefig into {out}"})
    cfg_path = plan.get("config_path")
    cfg_text = (project_dir / cfg_path).read_text(encoding="utf-8") if cfg_path else None
    m = manifest or {}
    packages = _trusted_part(props, "packages", rep.get("packages", []), warnings, [])
    inst = _install_info(install_info, warnings)
    if inst and inst["result"] != "ok":
        warnings.append(_install_warning(inst["result"], plan.get("install")))
    sw = _setup_failed(setup_info)
    if sw:
        warnings.append(sw)
    lock_updated = bool(inst and inst["result"] == "ok" and inst["lock_updated"] and c.get("lock") == "auto"
                        and (plan.get("install") or "").endswith("uv.lock"))
    lock_commit = _lock_update(plan, project_dir, new_lock, lock_moved, warnings) if lock_updated else None
    repro = deps.label(dev=plan["dev"], install=plan.get("install"), project_dir=project_dir,
                       packages=packages, lock_updated=lock_updated)
    if repro["label"] == "recorded":
        runner = rep.get("runner") if isinstance(rep.get("runner"), dict) else {}
        header = [f"oda-lock.txt from run {ctx['run_id']} of {ctx['repo']} at commit {ctx['sha'][:12]}"]
        if runner.get("python"):
            header.append(f"built on the runner: Python {runner['python']} on {runner.get('os')} {runner.get('arch')}")
        text = deps.lock_txt(packages, header)
        for d in (results_dir, archive_dir):
            (d / "oda-lock.txt").write_text(text, encoding="utf-8")
        archive_files.append({"path": "oda-lock.txt", "size": (archive_dir / "oda-lock.txt").stat().st_size,
                              "sha256": sha256_file(archive_dir / "oda-lock.txt")})
        prev = deps.previous_record(Path(history), plan["profile"], ctx["run_id"]) if history else None
        if prev and packages and (inst is None or inst["result"] == "ok") and \
                Draft202012Validator(props["packages"]).is_valid(prev.get("packages")):
            changes = deps.packages_diff(prev["packages"], packages)
            if changes:
                warnings.append({"code": "packages_changed", "message": deps.change_message(changes, prev["run"]["id"])})
    code = [{"repo": x.get("repo"), "commit": x.get("commit"), "pinned": bool(x.get("pinned"))}
            for x in (libraries or []) if isinstance(x, dict) and x.get("kind") == "code"]
    if not Draft202012Validator(props["code_repos"]).is_valid(code):
        warnings.append({"code": "stage_report_invalid", "message": "stage's list of code repos did not fit, so it was left out"})
        code = []
    following = [x["repo"] for x in code if not x["pinned"]]
    if following and repro["label"] == "locked":
        # A repo that follows its branch can give a rerun other code; its commit is recorded.
        repro = {**repro, "label": "recorded",
                 "reason": f"{', '.join(following)} {'follows' if len(following) == 1 else 'follow'} the latest commit, "
                           "so a rerun may get other code; the commit used is in code_repos below (pin it in oda.yml "
                           "as owner/repo@<commit> to make runs locked)"}
    libs = [{"repo": x.get("repo"), "commit": x.get("commit")} for x in (libraries or [])
            if isinstance(x, dict) and x.get("kind") != "code"]
    if not Draft202012Validator(props["private_libraries"]).is_valid(libs):
        warnings.append({"code": "stage_report_invalid", "message": "stage's list of private libraries did not fit, so it was left out"})
        libs = []
    rec = {
        "run_record": 1,
        "created_at": None,
        "run": {"id": ctx["run_id"], "attempt": ctx["attempt"],
                "url": f"{ctx['server_url']}/{ctx['repo']}/actions/runs/{ctx['run_id']}",
                "event": ctx["event"], "triggered_by": ctx["actor"], "workflow_ref": ctx["workflow_ref"]},
        "repo": {"name": ctx["repo"], "commit": ctx["sha"], "ref": ctx["ref"]},
        "oda": {"version": ctx["oda_version"], "commit": ctx["oda_commit"]},
        "profile": {"name": plan["profile"], "config_path": cfg_path,
                    "config_sha256": hashlib.sha256(cfg_text.encode()).hexdigest() if cfg_text is not None else None,
                    "config_text": cfg_text},
        "dev": plan["dev"],
        "reproducibility": repro,
        "runner": _trusted_part(props, "runner", rep.get("runner"), warnings, None),
        "packages": packages,
        "private_libraries": libs,
        "code_repos": code,
        "inputs": {"source": c["data"]["source"], "count": m.get("count", 0), "total_bytes": m.get("total_bytes", 0),
                   "expect_files": c["data"].get("expect_files"), "manifest_sha256": m.get("manifest_sha256"),
                   "files": m.get("files", [])},
        "status": status,
        "exit_code": _trusted_part(props, "exit_code", rep.get("exit_code"), warnings, None),
        "timings": {"stage_seconds": ctx.get("stage_seconds"),
                    "analyze_seconds": _num(rep.get("analyze_seconds")),
                    "command_seconds": _num(rep.get("command_seconds")), "record_seconds": None},
        "outputs": {"files_written": rep.get("files_written") if isinstance(rep.get("files_written"), int) and rep["files_written"] >= 0 else None,
                    "results_dir": plan["results_dir"], "committed": committed,
                    "committed_bytes": sum(f["size"] for f in committed), "published": published,
                    "archive": None, "release": None},
        "warnings": warnings,
    }
    prep = Prepared(rec, results_dir, archive_dir, committed, [r for r, _ in archived],
                    sorted(archive_files, key=lambda f: f["path"]), cap_exceeded, lock_commit, published_to)
    finish(prep, archive=None, release=None, record_seconds=None, write_only=True)
    return prep


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 else None


def finish(prep: Prepared, *, archive, release, record_seconds, write_only=False) -> dict:
    rec = copy.deepcopy(prep.record)
    rec["created_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rec["outputs"]["archive"] = {**archive, "files": prep.archive_files} if archive else None
    rec["outputs"]["release"] = release
    rec["timings"]["record_seconds"] = record_seconds
    errors = [f"{'/'.join(map(str, e.path))}: {e.message}" for e in
              Draft202012Validator(load_schema("run_record")).iter_errors(rec)]
    if errors and not write_only:
        raise SystemExit("the run record does not match run_record.v1.json: " + "; ".join(errors))
    text = json.dumps(rec, indent=2, ensure_ascii=False) + "\n"
    (prep.results_dir / "run_record.json").write_text(text, encoding="utf-8")
    (prep.archive_dir / "run_record.json").write_text(text, encoding="utf-8")
    return rec
