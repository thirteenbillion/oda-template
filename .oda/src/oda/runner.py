"""Run the user's command the way analyze must: placeholders filled, keyboard
input closed, plotting and thread guards set, the whole process group stopped at the timeout.
Standard library only."""
from __future__ import annotations

import os
import shlex
import signal
import subprocess
import time
from pathlib import Path

GUARDS = {"MPLBACKEND": "Agg", "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
          "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1", "BLIS_NUM_THREADS": "1",
          "VECLIB_MAXIMUM_THREADS": "1", "PYTHONUNBUFFERED": "1"}


def cores() -> int:
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:
        return os.cpu_count() or 1


def fill(template: str, *, data: Path, out: Path, config: Path | None, code: Path | None = None) -> str:
    vals = {"data": shlex.quote(str(data)), "out": shlex.quote(str(out)),
            "config": shlex.quote(str(config)) if config else "''",
            "code": shlex.quote(str(code)) if code else "''"}
    for k, v in vals.items():
        template = template.replace("{" + k + "}", v)
    return template


def run_command(template: str, *, cwd: Path, data: Path, out: Path, config: Path | None,
                timeout_s: float, extra_env: dict | None = None, code: Path | None = None) -> dict:
    cmd = fill(template, data=data, out=out, config=config, code=code)
    code_env = {}
    repos = sorted(str(p) for p in Path(code).iterdir() if p.is_dir()) if code and Path(code).is_dir() else []
    if repos:
        # Each code repo's top level is importable, and ODA_CODE names the folder.
        code_env = {"ODA_CODE": str(code),
                    "PYTHONPATH": os.pathsep.join(repos + ([os.environ["PYTHONPATH"]] if os.environ.get("PYTHONPATH") else []))}
    env = {**os.environ, **GUARDS, **code_env, "ODA_CORES": str(cores()), "ODA_DATA": str(data),
           "ODA_FONTS": str(Path(__file__).resolve().parent / "fonts"),     # the figures' font
           "ODA_OUT": str(out), "ODA_CONFIG": str(config or ""), **(extra_env or {})}
    env.pop("DISPLAY", None)
    t0 = time.monotonic()
    p = subprocess.Popen(["bash", "-c", cmd], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                         start_new_session=True)
    timed_out = False
    try:
        code = p.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        for sig, grace in ((signal.SIGTERM, 20), (signal.SIGKILL, 5)):
            try:
                os.killpg(p.pid, sig)
            except ProcessLookupError:
                break
            try:
                p.wait(timeout=grace)
                break
            except subprocess.TimeoutExpired:
                continue
        code = None
    # Anything the command left running in its group goes too, so nothing writes into {out} later.
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    return {"exit_code": code, "timed_out": timed_out, "command_seconds": round(time.monotonic() - t0, 2)}


def main(argv=None) -> int:
    """Analyze's entry point: python -I runner.py [--setup] --plan plan.json --cwd DIR --data D --out O --write R.

    With --setup it runs run.setup instead of the command, in the same environment and with
    the same timeout, and exits 1 if it fails, so the command never runs after a failed setup."""
    import argparse
    import json
    ap = argparse.ArgumentParser()
    for a in ("--plan", "--cwd", "--data", "--out", "--write"):
        ap.add_argument(a, required=True)
    ap.add_argument("--setup", action="store_true")
    ap.add_argument("--code", default="", help="where analyze unpacked run.code_repos")
    a = ap.parse_args(argv)
    plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
    cwd = Path(a.cwd)
    cfg = plan.get("config_path")
    what = "run.setup" if a.setup else "command"
    template = (plan["config"]["run"].get("setup") or "") if a.setup else plan["config"]["run"]["command"]
    if a.setup and not template.strip():
        Path(a.write).write_text(json.dumps({"exit_code": 0, "timed_out": False, "command_seconds": 0.0,
                                             "skipped": True}), encoding="utf-8")
        print("no run.setup")
        return 0
    r = run_command(template, cwd=cwd, data=Path(a.data), out=Path(a.out),
                    config=(cwd / cfg) if cfg else None, timeout_s=plan["timeout_minutes"] * 60,
                    code=Path(a.code) if a.code else None)
    Path(a.write).write_text(json.dumps(r), encoding="utf-8")
    print(f"{what} {'timed out' if r['timed_out'] else 'exited ' + str(r['exit_code'])} after {r['command_seconds']} s")
    if a.setup and (r["timed_out"] or r["exit_code"] != 0):
        why = "was stopped at run.timeout_minutes" if r["timed_out"] else f"exited with code {r['exit_code']}"
        print(f"::error title=ODA::run.setup {why}, so ODA did not run your command. Its output is above. "
              "Expected: setup commands that succeed on a fresh Ubuntu runner. "
              "Example: setup: sudo apt-get install -y r-base", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
