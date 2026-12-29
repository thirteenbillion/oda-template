"""File patterns as oda.yml defines them, shared by the client and the workflows.

`*` matches any characters within one folder, `?` one character, `**` any number of
folders: `**/*.csv` matches a.csv at the top level and s1/deep/a.csv; `summary/**`
matches everything under summary/. Paths are relative, with forward slashes.
"""
from __future__ import annotations

import re
from functools import lru_cache


@lru_cache(maxsize=512)
def _compile(pattern: str) -> re.Pattern:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out += "(?:.*/)?"
            i += 3
        elif pattern.startswith("/**", i) and i + 3 == len(pattern):
            out += "/.+"
            i += 3
        elif pattern.startswith("**", i):
            out += ".*"
            i += 2
        elif pattern[i] == "*":
            out += "[^/]*"
            i += 1
        elif pattern[i] == "?":
            out += "[^/]"
            i += 1
        else:
            out += re.escape(pattern[i])
            i += 1
    return re.compile(out + r"\Z")


def match(pattern: str, path: str) -> bool:
    return _compile(pattern).match(path) is not None


def match_any(patterns, path: str) -> bool:
    return any(match(p, path) for p in patterns)
