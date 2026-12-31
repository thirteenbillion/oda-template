"""The programs the client drives: the user's own `gh` login, git, ssh-keygen and uv.

Every call goes through `run`, which never puts a secret on a command line: secrets go on
standard input only. The client never asks for, stores or prints a
personal access token; GitHub access is whatever `gh auth login` gave the user.

ODA_GH and ODA_SSH_KEYGEN name a different executable, for ODA's own tests.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


class ToolError(SystemExit):
    """A message for the user, naming what is wrong, what was expected, and an example."""

    def __init__(self, msg: str):
        super().__init__(f"oda: {msg}")


WINDOWS_GH = [r"C:\Program Files\GitHub CLI\gh.exe", r"C:\Program Files (x86)\GitHub CLI\gh.exe"]


def find_gh() -> str:
    if os.environ.get("ODA_GH"):
        return os.environ["ODA_GH"]
    found = shutil.which("gh")
    if found:
        return found
    if sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "GitHub CLI" / "gh.exe"
        for c in WINDOWS_GH + [str(local)]:
            if Path(c).is_file():
                return c
    raise ToolError("the GitHub command line tool, gh, is not installed or not on PATH. "
                    "Expected: gh, logged in as you. Example: install it from https://cli.github.com, "
                    "then run  gh auth login . On Windows it usually installs to "
                    r"C:\Program Files\GitHub CLI\gh.exe.")


def find_keygen() -> str:
    found = os.environ.get("ODA_SSH_KEYGEN") or shutil.which("ssh-keygen")
    if not found and sys.platform == "win32":
        c = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "OpenSSH" / "ssh-keygen.exe"
        found = str(c) if c.is_file() else None
    if not found:
        raise ToolError("ssh-keygen was not found. Expected: OpenSSH's ssh-keygen, which ships with Windows 10 and "
                        "later, macOS and Linux. Example: on Windows, Settings > Apps > Optional features > OpenSSH Client.")
    return found


def find_uv() -> str:
    try:
        from uv import find_uv_bin
        return find_uv_bin()
    except (ImportError, FileNotFoundError):
        found = shutil.which("uv")
        if found:
            return found
    raise ToolError("uv was not found. Expected: uv, which installs with the oda client. "
                    "Example: uv tool upgrade odaflow (or pip install --upgrade odaflow), or see https://docs.astral.sh/uv/.")


def run(cmd: list, *, stdin: str | None = None, cwd=None, check: bool = True):
    """Run a program; stdin carries any secret. Returns the completed process."""
    cmd = [str(c) for c in cmd]
    r = subprocess.run(cmd, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)
    if check and r.returncode != 0:
        name = Path(cmd[0]).stem
        detail = (r.stderr or r.stdout).strip()
        raise ToolError(f"{name} {' '.join(cmd[1:3])} failed: {detail or 'exit ' + str(r.returncode)}")
    return r


def gh(*args, stdin: str | None = None, check: bool = True, cwd=None):
    return run([find_gh(), *args], stdin=stdin, check=check, cwd=cwd)


def gh_json(*args, cwd=None):
    out = gh(*args, cwd=cwd).stdout
    return json.loads(out) if out.strip() else None


def git(*args, cwd=None, check: bool = True):
    return run(["git", *args], cwd=cwd, check=check)


def need_login():
    """Stop with a clear message unless gh is logged in. Never asks for a token."""
    r = gh("auth", "status", check=False)
    if r.returncode != 0:
        raise ToolError("gh is not logged in to GitHub. Expected: your own GitHub login in gh. "
                        "Example: run  gh auth login  and choose GitHub.com and a browser login. "
                        "ODA never asks for a token.")


def repo_name(cwd=None) -> str:
    """owner/repo of the GitHub repo this folder belongs to."""
    d = gh_json("repo", "view", "--json", "nameWithOwner", cwd=cwd)
    if not d or "/" not in d.get("nameWithOwner", ""):
        raise ToolError("this folder is not a clone of a GitHub repo. Expected: a git repo whose origin is on "
                        "GitHub. Example: gh repo clone you/yourproject, then run oda inside it.")
    return d["nameWithOwner"]


def set_secret(repo: str, name: str, value: str):
    """gh secret set, with the value on standard input only."""
    gh("secret", "set", name, "--repo", repo, stdin=value)


def secret_names(repo: str) -> set:
    d = gh_json("secret", "list", "--repo", repo, "--json", "name") or []
    return {s["name"] for s in d}
