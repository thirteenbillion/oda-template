"""Private libraries, as stage sees them.

Stage fetches each library's source at the commit uv.lock records, with that library's
deploy key, and builds nothing. This module only reads the lock and checks what oda.yml
asks for. Standard library only.
"""
from __future__ import annotations

import re
import tomllib
from urllib.parse import urlsplit

SHA_RE = re.compile(r"^[0-9a-f]{40}$")
EXAMPLE = "Example: in the project, run  oda library add you/yourlib  and commit the uv.lock it updates."


class LibraryError(Exception):
    pass


def _key(url: str) -> str:
    u = urlsplit(url)
    return f"{u.netloc.lower()}{u.path.lower().removesuffix('/').removesuffix('.git')}"


def code_repos(repos: list, owner: str) -> list:
    """[{repo, url, commit, pinned, kind, ssh_url}] for each of run.code_repos: the pinned
    commit, or HEAD (the default branch), which stage resolves when it fetches."""
    out = []
    for item in repos or []:
        repo, _, sha = item.partition("@")
        if repo.split("/")[0].lower() != owner.lower():
            raise LibraryError(
                f"run.code_repos: {repo} is not owned by {owner}, the owner of this project. ODA fetches only your "
                f"own repos, from the same account. Expected: a repo under {owner}/. "
                f"Example: in the project, run  oda code add {owner}/your-scripts")
        out.append({"repo": repo, "url": f"https://github.com/{repo}", "commit": sha or "HEAD", "pinned": bool(sha),
                    "kind": "code", "ssh_url": f"git@github.com:{repo}.git"})
    return out


def locked_libraries(lock_text: str | None, repos: list, owner: str) -> list:
    """[{repo, url, commit, ssh_url}] for each of run.private_libraries, in order."""
    if not repos:
        return []
    for r in repos:
        if r.split("/")[0].lower() != owner.lower():
            raise LibraryError(
                f"run.private_libraries: {r} is not owned by {owner}, the owner of this project. "
                "ODA fetches only your own private libraries, from repos of the same account. "
                f"Expected: a repo under {owner}/. {EXAMPLE}")
    if lock_text is None:
        raise LibraryError("run.private_libraries needs a uv.lock, which records the exact commit of each library, "
                           f"and this project has none. Expected: a committed uv.lock. {EXAMPLE}")
    try:
        packages = tomllib.loads(lock_text).get("package", [])
    except tomllib.TOMLDecodeError as e:
        raise LibraryError(f"uv.lock could not be read ({e}). Expected: the file uv lock writes. {EXAMPLE}") from None
    sources = {}
    for p in packages:
        git = (p.get("source") or {}).get("git") if isinstance(p, dict) else None
        if isinstance(git, str):
            base = git.split("#")[0].split("?")[0]
            sources[_key(base)] = (base, git.split("#")[1] if "#" in git else "")
    out = []
    for r in repos:
        url = f"https://github.com/{r}"
        if _key(url) not in sources:
            raise LibraryError(
                f"run.private_libraries lists {r}, but uv.lock has no git dependency on {url}. "
                f"Expected: {r} in pyproject.toml as a git dependency, locked. {EXAMPLE}")
        base, commit = sources[_key(url)]
        if not SHA_RE.match(commit):
            raise LibraryError(f"uv.lock records {r} without a full commit ({commit[:50]!r}). "
                               f"Expected: a 40-character commit after #. {EXAMPLE}")
        out.append({"repo": r, "url": base, "commit": commit, "ssh_url": f"git@github.com:{r}.git"})
    return out
