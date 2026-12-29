"""Plan a run: check oda.yml, resolve the profile, and decide where results will go."""
from __future__ import annotations

import copy
import difflib
import re
from pathlib import Path

from . import analyses, deps

GITHUB_JOB_LIMIT = 360   # minutes; GitHub stops any job here
COMMAND_LIMIT = 350      # leaves analyze 10 minutes to install and save the outputs
from .validate import Problem, validate_file

# A fetch run: files copied from the data folder as they are, attached to a release.
FETCH_MAX_FILES = 1000
FETCH_MAX_MB = 1000
FETCH_EXAMPLE = "2026-09-15_signal/*.csv 2026-09-15_signal/notes.txt"
_PATTERN = re.compile(r"^(?!/)(?![A-Za-z]:)(?!.*(^|/)\.\.(/|$))[^\\\s,]+$")


def parse_fetch(text: str):
    """(patterns, None), or (None, Problem) when a pattern is not a relative file pattern."""
    pats = [p for p in re.split(r"[\s,]+", text or "") if p]
    if not pats:
        return None, Problem("error", "fetch", None, "fetch is set but names no file pattern.",
                             "file patterns in your data folder, separated by spaces", FETCH_EXAMPLE)
    for p in pats:
        if not _PATTERN.match(p):
            return None, Problem("error", "fetch", None, f"{p!r} is not a file pattern ODA can use.",
                                 "patterns relative to your data folder, with forward slashes, no '..' and no leading /",
                                 FETCH_EXAMPLE)
    return pats, None


def _fetch_config(c: dict, pats: list) -> dict:
    """oda.yml's settings turned into a fetch: only ODA's copy runs, nothing is committed but
    the run record, and the files go to a release. Only excludes naming a whole folder are kept,
    to keep listing fast; the person named the files they want."""
    c = copy.deepcopy(c)
    keep_out = [p for p in c["data"]["exclude"] if p.endswith("/**") and not any(ch in p[:-3] for ch in "*?[")]
    c["data"].update(include=pats, exclude=keep_out, expect_files=[1, FETCH_MAX_FILES])
    c["run"].update(command="cp -a {data}/. {out}/", setup="", install=None, private_libraries=[], code_repos=[])
    c["outputs"].update(commit=[], publish=[], archive_exclude=[], keep=True, retention_days=1)
    c["lock"] = "manual"
    c["dev"] = False
    c["profiles"] = {"fetch": {}}
    return c


def check_analysis(project_dir: Path, analysis: str):
    """A Problem if analysis is not analyses/<name> with a run.py in it, else None."""
    parts = analysis.split("/")
    ex = "analyses/2026-11-26_mean-peak-current"
    if len(parts) != 2 or parts[0] != "analyses" or parts[1] in ("", ".", ".."):
        return Problem("error", "analysis", None, f"{analysis!r} is not a folder directly under analyses/.",
                       "analyses/<name>", ex)
    if not analyses.NAME.match(parts[1]):
        return Problem("error", "analysis", None, f"{parts[1]!r} has characters an analysis name cannot have.",
                       "a name of letters, digits, '.', '_' and '-'", ex)
    if not (project_dir / analysis / "run.py").is_file():
        return Problem("error", "analysis", None, f"{analysis} has no run.py in it at this commit.",
                       f"{analysis}/run.py, the script to run", f"{ex}/run.py")
    return None


def make_plan(project_dir: Path, profile: str | None, *, dry_run: bool, keep: bool, dev: bool,
              run_id: int, attempt: int, today: str, analysis: str | None = None,
              fetch: str | None = None):
    project_dir = Path(project_dir)
    if not (project_dir / "oda.yml").is_file():
        return None, [Problem("error", "(whole file)", None, f"There is no oda.yml in {project_dir}.",
                              "an oda.yml at the top of the project", "oda: 1")]
    r = validate_file(project_dir / "oda.yml")
    errors = [p for p in r.problems if p.severity == "error"]
    if errors:
        return None, r.problems
    c = r.config
    pats = None
    fetch = (fetch or "").strip()
    if fetch:
        if analysis:
            return None, [Problem("error", "fetch", None, "A run cannot both fetch files and run an analysis.",
                                  "fetch or analysis, not both", FETCH_EXAMPLE)]
        if c["data"]["source"] not in ("drive", "rclone"):
            return None, [Problem("error", "fetch", None,
                                  f"fetch copies files from your data folder, but data.source is {c['data']['source']}.",
                                  "data.source: drive or rclone in oda.yml", "data:\n  source: drive")]
        pats, bad = parse_fetch(fetch)
        if bad:
            return None, [bad]
        c = _fetch_config(c, pats)
        profile = "fetch"
    if analysis:
        # The bridge: the project's settings, but the analysis's own script, results beside it.
        bad = check_analysis(project_dir, analysis)
        if bad:
            return None, [bad]
        c = copy.deepcopy(c)
        # Copy the script into {out} first, so each run keeps the exact version it ran.
        c["run"]["command"] = f"cd {analysis} && cp run.py {{out}}/run.py && python run.py --data {{data}} --out {{out}}"
        c["outputs"]["commit"] = ["**"]
        c["outputs"]["publish"] = []          # A chat-saved script never writes outside its results
        c["profiles"] = {"analysis": {}}
        profile = "analysis"
    names = list(c["profiles"])
    name = profile or r.default_profile
    if name not in names:
        guess = difflib.get_close_matches(name, names, n=1)
        msg = f'There is no profile "{name}" in oda.yml.' + (f' Did you mean "{guess[0]}"?' if guess else "")
        return None, [Problem("error", "profile", None, msg, "one of: " + ", ".join(names),
                              f"profile: {names[0]}")]
    own = (c["profiles"][name] or {}).get("command") if not (analysis or pats) else None
    if own:
        c = copy.deepcopy(c)
        c["run"]["command"] = own          # This profile's own command
    cfg = c["profiles"][name].get("config")
    if cfg and not (project_dir / cfg).is_file():
        return None, [Problem("error", f"profiles.{name}.config", None,
                              f"Profile {name} points at {cfg}, which is not in the repo at this commit.",
                              "a config file that exists, committed to the repo", f"config: {cfg}")]
    # GitHub stops any job at 360 minutes, and analyze needs about 10 more than the command for
    # checkout, install and saving the outputs. So ODA's own timeout must fire first.
    warnings = [p for p in r.problems if p.severity == "warning"]
    timeout = c["run"]["timeout_minutes"]
    if timeout > COMMAND_LIMIT:
        warnings.append(Problem("warning", "run.timeout_minutes", None,
                                f"{timeout} minutes leaves no room under GitHub's 6-hour limit for one job, so ODA stops "
                                f"your command at {COMMAND_LIMIT} minutes, which still lets it save what was written.",
                                f"at most {COMMAND_LIMIT}", f"timeout_minutes: {COMMAND_LIMIT}"))
        timeout = COMMAND_LIMIT
    dev = bool(dev or c["dev"])
    keep = bool(keep or c["outputs"]["keep"])
    folder = "dev" if dev else name
    suffix = f"_{attempt}" if attempt and attempt > 1 else ""
    return {
        "config": c, "profile": name, "config_path": cfg, "keep": keep, "dev": dev,
        "dry_run": bool(dry_run), "results_dir": (f"{analysis}/results/{today}_{run_id}{suffix}" if analysis
                                          else f"results/{folder}/{today}_{run_id}{suffix}"),
        "analysis": analysis or None,
        "fetch": pats,
        "timeout_minutes": timeout,
        "analyze_timeout_job": min(timeout + 10, GITHUB_JOB_LIMIT),
        "python": c["run"]["python"], "data_source": c["data"]["source"],
        "run_id": run_id, "attempt": attempt,
        # The dependency file, chosen once here so analyze and record agree on it.
        "install": None if pats else deps.resolve_install(c, project_dir),
    }, warnings
