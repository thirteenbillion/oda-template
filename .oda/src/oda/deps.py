"""Dependencies as record sees them: which file was installed, the
reproducibility label, oda-lock.txt, and what changed since the last run.

Runs in record. `packages` comes from analyze and is data; the dependency files come from the
repo at the run's commit. Standard library only.
"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

MAX_LOCK_BYTES = 5_000_000
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(.*)$")


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def resolve_install(config: dict, project_dir: Path) -> str | None:
    """The dependency file, relative to the project: run.install, else uv.lock, else
    requirements.txt. With lock: auto and only a pyproject.toml, ODA makes the uv.lock."""
    explicit = config["run"].get("install")
    if explicit:
        return explicit
    for f in ("uv.lock", "requirements.txt"):
        if (project_dir / f).is_file():
            return f
    if config.get("lock") == "auto" and (project_dir / "pyproject.toml").is_file():
        return "uv.lock"
    return None


# ---- reading dependency files ----

def _git_rev(url: str) -> str | None:
    """The revision after @ in a git+ URL's path, or None."""
    path = urlsplit(url.removeprefix("git+").split("#")[0]).path
    return path.rsplit("@", 1)[1] if "@" in path.rsplit("/", 1)[-1] else None


def _requirement(line: str):
    """(name, pin) for one PEP 508 line. pin is ("==", v), ("git", sha), ("url", u),
    "moving" or None (not pinned)."""
    line = line.split(" #")[0].split(" --hash")[0].strip()
    if not line or line.startswith(("#", "-")):
        return None
    if line.startswith("git+"):
        name = re.search(r"[#&]egg=([A-Za-z0-9._-]+)", line)
        rev = _git_rev(line)
        return (norm(name.group(1)) if name else line, ("git", rev) if rev and SHA_RE.match(rev) else "moving")
    m = _NAME.match(line.split(";")[0])
    if not m:
        return None
    name, rest = norm(m.group(1)), m.group(3).strip()
    if rest.startswith("@"):
        url = rest[1:].strip()
        if url.startswith("git+"):
            rev = _git_rev(url)
            return name, ("git", rev) if rev and SHA_RE.match(rev) else "moving"
        return name, ("url", url)
    spec = re.fullmatch(r"===?\s*([^\s,*]+)", rest)
    return name, ("==", spec.group(1)) if spec else None


def parse_requirements(text: str):
    """(pins, loose, moving) from a requirements file: pins maps a name to its exact pin;
    loose and moving list names, in file order."""
    pins, loose, moving, names = {}, [], [], {}
    for raw in text.splitlines():
        r = _requirement(raw)
        if r is None:
            continue
        name, pin = r
        display = re.split(r"[\s\[=<>!~;@]", raw.strip(), maxsplit=1)[0]
        if pin == "moving":
            m = re.search(r"[#&]egg=([A-Za-z0-9._-]+)", raw)
            moving.append(m.group(1) if raw.strip().startswith("git+") and m else display)
        elif pin is None:
            loose.append(display)
        else:
            pins[name] = pin
    return pins, loose, moving


def _pyproject(text: str):
    """(pins, loose, moving) from pyproject.toml's dependencies and [tool.uv.sources]."""
    data = tomllib.loads(text)
    pins, loose, moving = parse_requirements("\n".join(data.get("project", {}).get("dependencies", [])))
    for name, src in (data.get("tool", {}).get("uv", {}).get("sources", {}) or {}).items():
        for s in (src if isinstance(src, list) else [src]):
            if isinstance(s, dict) and "git" in s:
                rev = s.get("rev")
                if rev and SHA_RE.match(rev):
                    pins[norm(name)] = ("git", rev)
                    loose[:] = [x for x in loose if norm(x) != norm(name)]
                elif name not in moving:
                    moving.append(name)
                    loose[:] = [x for x in loose if norm(x) != norm(name)]
    return pins, loose, moving


def lock_versions(text: str | None) -> dict:
    """{name: set of versions}. A universal uv.lock can hold several versions of one package,
    one for each range of Python versions (its resolution-markers)."""
    out: dict = {}
    if text:
        for p in tomllib.loads(text).get("package", []):
            if "name" in p:
                out.setdefault(norm(p["name"]), set()).add(p.get("version"))
    return out


# ---- the label ----

def _names(items, n=6):
    items = list(items)
    return ", ".join(items[:n]) + (f" and {len(items) - n} more" if len(items) > n else "")


def _pinned(p: dict, pin) -> bool:
    if p["source"] == "git":
        return pin == ("git", p.get("commit"))
    if p["source"] == "url":
        return pin == ("url", p.get("url"))
    return pin == ("==", p["version"])


def label(*, dev: bool, install: str | None, project_dir: Path, packages: list,
          lock_updated: bool = False) -> dict:
    """locked, recorded or dev, with the reason. locked means every installed
    package is pinned, at the version installed, by the dependency file."""
    project_dir = Path(project_dir)
    lockfile = install if install and install.endswith("uv.lock") else None
    if dev:
        return {"label": "dev", "reason": "the run is marked dev", "lockfile": lockfile}
    path = project_dir / install if install else None
    text = path.read_text(encoding="utf-8") if path and path.is_file() else None
    if lockfile:
        if lock_updated:
            return {"label": "recorded", "lockfile": lockfile,
                    "reason": f"{install} was out of date with pyproject.toml, so ODA updated uv.lock in this run "
                              "and committed it with the results; the next run is locked"}
        versions = lock_versions(text)
        extra = [p["name"] for p in packages if p["version"] not in versions.get(norm(p["name"]), set())]
        if text is None or extra:
            why = f"{install} was not found" if text is None else f"{_names(extra)} {'was' if len(extra) == 1 else 'were'} installed but not from {install}"
            return {"label": "recorded", "lockfile": None,
                    "reason": f"{why}, so a rerun may install other versions; the exact versions are listed below and in oda-lock.txt"}
        return {"label": "locked", "lockfile": lockfile,
                "reason": f"every installed package came from {install}, at the version it pins"}
    if text is None:
        if not packages:
            return {"label": "locked", "lockfile": None,
                    "reason": "nothing was installed beyond Python itself, so a rerun installs the same software"}
        pins, moving = {}, []
    elif install.endswith("pyproject.toml"):
        pins, _, moving = _pyproject(text)
    else:
        pins, _, moving = parse_requirements(text)
    if moving:
        return {"label": "dev", "lockfile": None,
                "reason": f"{_names(moving)} {'points' if len(moving) == 1 else 'point'} at a branch, not a commit, "
                          "so the code can change between runs"}
    loose = [p["name"] for p in packages if p["source"] != "path" and not _pinned(p, pins.get(norm(p["name"])))]
    where = install or "a dependency file"
    if loose:
        return {"label": "recorded", "lockfile": None,
                "reason": f"{_names(loose)} {'is' if len(loose) == 1 else 'are'} not pinned exactly in {where}, so a rerun "
                          "may install other versions; the exact versions installed are listed below and in oda-lock.txt "
                          "beside this record, which you can commit and use as run.install"}
    return {"label": "locked", "lockfile": install,
            "reason": f"every installed package is pinned exactly in {install}"}


# ---- oda-lock.txt ----

def lock_txt(packages: list, header: list) -> str:
    """An exact requirements file of what was installed ('a lockfile to adopt')."""
    out = [f"# {h}" for h in header]
    out += ["# Every package this run installed, at the exact version. To make the next run locked,",
            "# commit this file and set run.install to its path in oda.yml.", ""]
    for p in sorted(packages, key=lambda p: norm(p["name"])):
        if p["source"] == "index":
            out.append(f"{p['name']}=={p['version']}")
        elif p["source"] == "git" and p.get("commit"):
            out.append(f"{p['name']} @ git+{p['url']}@{p['commit']}")
        elif p["source"] == "url" and p.get("url"):
            out.append(f"{p['name']} @ {p['url']}")
        else:
            out.append(f"# {p['name']} {p['version']} was installed from a local path, not pinned here")
    return "\n".join(out) + "\n"


# ---- what changed ----

def _show(p: dict) -> str:
    return f"{p['version']} ({p['commit'][:7]})" if p.get("source") == "git" and p.get("commit") else p["version"]


def _diff(old: dict, new: dict) -> list:
    out = []
    for k in sorted(set(old) | set(new)):
        o, n = old.get(k), new.get(k)
        if o != n:
            out.append({"name": k, "old": o, "new": n})
    return out


def packages_diff(old: list, new: list) -> list:
    names = {norm(p["name"]): p["name"] for p in old}
    names.update({norm(p["name"]): p["name"] for p in new})
    d = _diff({norm(p["name"]): _show(p) for p in old}, {norm(p["name"]): _show(p) for p in new})
    return [{**c, "name": names[c["name"]]} for c in d]


def change_message(changes: list, since_run) -> str:
    parts = []
    for c in changes:
        if c["old"] is None:
            parts.append(f"{c['name']} (added, {c['new']})")
        elif c["new"] is None:
            parts.append(f"{c['name']} (removed, was {c['old']})")
        else:
            parts.append(f"{c['name']} {c['old']} -> {c['new']}")
    return (f"package versions differ from run {since_run} of this profile, so compare the two runs' numbers "
            f"with care: {'; '.join(parts)}")


def previous_record(project_dir: Path, profile: str, run_id: int):
    """The newest committed run record of the same profile from an earlier run, or None."""
    best = None
    for f in Path(project_dir).glob("results/*/*/run_record.json"):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
            rid, prof = int(r["run"]["id"]), r["profile"]["name"]
        except (ValueError, KeyError, TypeError, OSError):
            continue
        if prof == profile and rid < run_id and (best is None or rid > best["run"]["id"]):
            best = r
    return best


# ---- lock: auto ----

def lock_diff(old_text: str | None, new_text: str) -> list:
    show = lambda vs: {k: ", ".join(sorted(v, key=str)) for k, v in vs.items()}
    return _diff(show(lock_versions(old_text)), show(lock_versions(new_text)))


def check_lockfile(data: bytes) -> str | None:
    """None if data looks like a uv.lock record may commit; else why not."""
    if len(data) > MAX_LOCK_BYTES:
        return f"it is {len(data) / 1e6:.1f} MB, over the {MAX_LOCK_BYTES / 1e6:.0f} MB a lockfile could need"
    try:
        doc = tomllib.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        return f"it is not a TOML file ({e})"
    if not isinstance(doc.get("version"), int) or not isinstance(doc.get("package"), list):
        return "it has no lockfile version or package list"
    return None
