"""Analyze's install step: install the project's packages into the run's
environment, refuse a stale uv.lock or, with lock: auto, update it.

Standard library only, run as a plain script (python -I install.py), because it runs in
analyze. It writes install.json into the handoff folder for record, which treats it as data,
plus lock/uv.lock when it updated the lock. Exit 1 on any failure, after writing install.json,
so the command never runs on a half-installed environment.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

LOCK_FIX = ("Example: run  oda lock  in the project (or  uv lock ), then commit uv.lock. "
            "Or set  lock: auto  in oda.yml and ODA updates the lock for you.")


def error(msg: str):
    print(f"::error title=ODA::{msg}".replace("\n", "%0A"), flush=True)


def run(cmd, **kw) -> subprocess.CompletedProcess:
    print("+ " + " ".join(map(str, cmd)), flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    sys.stdout.write(r.stdout)
    sys.stdout.write(r.stderr)
    sys.stdout.flush()
    return r


def git_config(libs: Path) -> Path | None:
    """Point each private library's GitHub URL at the source stage fetched."""
    listing = libs / "libraries.json"
    if not listing.is_file():
        return None
    lines = []
    for lib in json.loads(listing.read_text(encoding="utf-8")):
        if lib.get("kind") == "code":
            continue
        bare = libs / (lib["repo"].replace("/", "__") + ".git")
        lines.append(f'[url "file://{bare}"]\n\tinsteadOf = {lib["url"]}\n')
    gc = libs / "gitconfig"
    gc.write_text("".join(lines), encoding="utf-8")
    return gc


def checkout_code(libs: Path | None, code: Path) -> list:
    """Unpack each code repo stage fetched into code/<repo name>/, read-only and without
    .git, so the command can run or import it. Returns the repos unpacked."""
    code = Path(code)
    code.mkdir(parents=True, exist_ok=True)
    listing = Path(libs) / "libraries.json" if libs else None
    if not listing or not listing.is_file():
        return []
    done = []
    for lib in json.loads(listing.read_text(encoding="utf-8")):
        if lib.get("kind") != "code":
            continue
        bare = Path(libs) / (lib["repo"].replace("/", "__") + ".git")
        dest = code / lib["repo"].split("/")[1]
        dest.mkdir(parents=True, exist_ok=True)
        archive = subprocess.run(["git", "--git-dir", str(bare), "archive", "refs/oda/locked"], capture_output=True)
        if archive.returncode != 0:
            raise RuntimeError(f"could not unpack {lib['repo']}: {archive.stderr.decode(errors='replace')[:300]}")
        subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout, check=True)
        for p in [dest, *dest.rglob("*")]:
            if not p.is_symlink():
                p.chmod(p.stat().st_mode & ~0o222)
        done.append(lib["repo"])
        print(f"unpacked {lib['repo']} at {lib['commit'][:12]} into {dest}", flush=True)
    return done


def install(plan: dict, project: Path, venv: Path, python: str, handoff: Path, libs: Path | None) -> dict:
    inst = plan.get("install")
    mode = plan["config"].get("lock", "manual")
    env = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(venv)}
    if libs:
        gc = git_config(libs)
        if gc:
            env["GIT_CONFIG_GLOBAL"] = str(gc)
    info = {"result": "ok", "lock_updated": False, "install": inst}

    if run(["uv", "venv", "-q", "--python", python, str(venv)], env=env).returncode != 0:
        error("Could not create the run's Python environment. Expected: run.python to be a version uv can "
              "install. Example: python: \"3.11\"")
        return {**info, "result": "install_failed"}
    py = str(venv / "bin" / "python")
    if inst is None:
        print("no dependency file: nothing to install")
        return info

    if inst.endswith("uv.lock"):
        proj = project / os.path.dirname(inst)
        lock = proj / "uv.lock"
        stale = False
        if lock.is_file():
            r = run(["uv", "lock", "--check", "--project", str(proj)], env=env)
            if r.returncode != 0:
                if "needs to be updated" not in r.stdout + r.stderr:
                    error(f"uv could not check {inst} against pyproject.toml; its message is above. "
                          "Expected: a uv.lock that uv can read. " + LOCK_FIX)
                    return {**info, "result": "install_failed"}
                stale = True
        elif mode != "auto":
            error(f"run.install is {inst}, but there is no {inst} in the repo at this commit. "
                  "Expected: a committed uv.lock. " + LOCK_FIX)
            return {**info, "result": "lock_missing"}
        if (stale or not lock.is_file()) and mode != "auto":
            error(f"{inst} is out of date with pyproject.toml: a package was added or changed there without "
                  "updating the lock, so ODA did not run your command (it would not know which versions to "
                  "install). Expected: a uv.lock made from the current pyproject.toml. " + LOCK_FIX)
            return {**info, "result": "stale_lock"}
        if stale or not lock.is_file():
            print(f"lock: auto, and {inst} {'is out of date' if stale else 'does not exist'}: updating it, "
                  "keeping the versions it already pins")
            if run(["uv", "lock", "--project", str(proj)], env=env).returncode != 0:
                error(f"lock: auto could not update {inst}; uv's message is above. Expected: dependencies in "
                      "pyproject.toml that can all be installed together. Example: numpy>=2")
                return {**info, "result": "install_failed"}
            (handoff / "lock").mkdir(parents=True, exist_ok=True)
            shutil.copyfile(lock, handoff / "lock" / "uv.lock")
            info["lock_updated"] = True
        # --locked, not --frozen: refuses a lock that is out of date with pyproject.toml.
        r = run(["uv", "sync", "--locked", "--python", py, "--project", str(proj)], env=env)
    elif inst.endswith("pyproject.toml"):
        r = run(["uv", "pip", "install", "--python", py, str(project / os.path.dirname(inst))], env=env)
    else:
        r = run(["uv", "pip", "install", "--python", py, "-r", str(project / inst)], env=env)
    if r.returncode != 0:
        error(f"Installing from {inst} failed; uv's message is above. Expected: packages and versions that "
              "exist and can be installed together. Example: numpy==2.1.0")
        return {**info, "result": "install_failed"}
    return info


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    for a in ("--plan", "--project", "--venv", "--python", "--handoff"):
        ap.add_argument(a, required=True)
    ap.add_argument("--libs", default="")
    ap.add_argument("--code", default="", help="where to unpack run.code_repos")
    a = ap.parse_args(argv)
    handoff = Path(a.handoff)
    handoff.mkdir(parents=True, exist_ok=True)
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    info = install(plan, Path(a.project).resolve(), Path(a.venv), a.python, handoff,
                   Path(a.libs) if a.libs and Path(a.libs).is_dir() else None)
    if a.code and info["result"] == "ok":
        try:
            checkout_code(Path(a.libs) if a.libs else None, Path(a.code))
        except (RuntimeError, subprocess.CalledProcessError) as e:
            print(f"::error title=ODA::{e}. Expected: each repo in run.code_repos fetched by stage. "
                  "Example: run  oda code add <owner>/<repo>  again.", flush=True)
            info = {**info, "result": "code_failed"}
    (handoff / "install.json").write_text(json.dumps(info), encoding="utf-8")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"ok={'true' if info['result'] == 'ok' else 'false'}\n")
    return 0 if info["result"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
