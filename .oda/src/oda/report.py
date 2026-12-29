"""Analyze's report on its own environment, run with the project's Python.

Standard library only, and run as a plain script (python -I report.py), because it runs
in the user's environment. Record treats everything here as data and checks it against
the run record schema before using any of it.
"""
import argparse
import json
import os
import platform
import sys
from importlib import metadata


def packages():
    out = []
    for d in metadata.distributions():
        name = d.metadata.get("Name")
        if not name:
            continue
        src, url, commit = "index", None, None
        raw = d.read_text("direct_url.json")
        if raw:
            try:
                du = json.loads(raw)
                url = du.get("url")
                if "vcs_info" in du:
                    src, commit = "git", du["vcs_info"].get("commit_id")
                elif url and url.startswith("file:"):
                    src = "path"
                else:
                    src = "url"
            except ValueError:
                pass
        out.append({"name": name, "version": d.version, "source": src, "url": url, "commit": commit})
    return sorted({p["name"].lower(): p for p in out}.values(), key=lambda p: p["name"].lower())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exit-code", default="")
    ap.add_argument("--timed-out", action="store_true")
    ap.add_argument("--command-seconds", type=float)
    ap.add_argument("--analyze-seconds", type=float)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--write", required=True)
    a = ap.parse_args()
    n = sum(len(fs) for _, _, fs in os.walk(a.out_dir))
    rep = {
        "exit_code": int(a.exit_code) if a.exit_code not in ("", "None") else None,
        "timed_out": a.timed_out, "command_seconds": a.command_seconds, "analyze_seconds": a.analyze_seconds,
        "files_written": n,
        "runner": {"image": os.environ.get("ImageOS", "unknown"), "image_version": os.environ.get("ImageVersion", "unknown"),
                   "os": os.environ.get("RUNNER_OS", platform.system()), "arch": os.environ.get("RUNNER_ARCH", platform.machine()),
                   "python": platform.python_version()},
        "packages": packages(),
    }
    with open(a.write, "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=2)


if __name__ == "__main__":
    sys.exit(main())
