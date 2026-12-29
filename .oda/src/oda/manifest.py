"""The fingerprint of a run's inputs: every staged file with its size and SHA-256."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from .validate import Problem


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build(root: Path, expect):
    root = Path(root)
    files, problems = [], []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for name in sorted(filenames):
            p = Path(dirpath, name)
            rel = p.relative_to(root).as_posix()
            if p.is_symlink() or not p.is_file():
                problems.append(Problem("warning", "data", None, f"Skipped {rel}: it is a link, not a file.",
                                        "ordinary files only", "data/session1/a.csv"))
                continue
            files.append({"path": rel, "size": p.stat().st_size, "sha256": sha256_file(p)})
    files.sort(key=lambda f: f["path"])
    listing = "".join(f"{f['sha256']}  {f['path']}\n" for f in files)
    m = {"count": len(files), "total_bytes": sum(f["size"] for f in files), "expect_files": expect,
         "manifest_sha256": hashlib.sha256(listing.encode()).hexdigest(), "files": files}
    if expect and not (expect[0] <= len(files) <= expect[1]):
        problems.insert(0, Problem(
            "error", "data.expect_files", None,
            f"Staged {len(files)} files; expected {expect[0]} to {expect[1]}. Check data.include and data.exclude, "
            "and that the folder is shared with your service account.",
            "data.include and data.exclude matching between the two numbers in expect_files",
            f"expect_files: [{expect[0]}, {expect[1]}]"))
    return m, problems
