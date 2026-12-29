"""Which files a run stages: ODA's pattern rules (oda.globs) applied to a list of paths.

For Drive, rclone first lists the folder, pruning only folders that an exclude names whole
(`experiments_runs/**`), and ODA then selects from that listing with its own rules. rclone's
own pattern rules differ (an unanchored `*.csv` matches at any depth), so they are never
used to decide what a pattern means.
"""
from __future__ import annotations

import os
from pathlib import Path

from .globs import match_any

NEVER = (".git/", "results/")


def select(paths, include, exclude) -> list[str]:
    return sorted(p for p in paths if match_any(include, p) and not match_any(exclude, p))


def rclone_prune_rules(exclude) -> list[str]:
    """rclone filter lines that skip whole folders an exclude names as `folder/**`."""
    out = []
    for pat in exclude:
        if pat.endswith("/**") and not any(c in pat[:-3] for c in "*?["):
            out.append(f"- /{pat}")
    return out


def repo_files(root: Path, include, exclude) -> list[str]:
    """Files in the project checkout matching the patterns, never .git/ or results/."""
    root = Path(root)
    found = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        rel_dir = "" if rel_dir == "." else rel_dir + "/"
        dirnames[:] = [d for d in dirnames if not (rel_dir + d + "/").startswith(NEVER)]
        for f in filenames:
            rel = rel_dir + f
            if not rel.startswith(NEVER) and not Path(dirpath, f).is_symlink():
                found.append(rel)
    return select(found, include, exclude)
