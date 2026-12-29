"""Build a prefilled GitHub "new file" link that saves a chat-written script as
analyses/<name>/run.py (the oda skill's bridge, references/bridge.md).

    python make_link.py --repo you/project --branch main --name 2026-11-26_means --file run.py

Spaces are sent as + (measured to decode correctly). GitHub refuses addresses over
8,191 characters and the last stretch below that is unreliable, so links over 8,000 are refused.
"""
import argparse
import re
import sys
import urllib.parse

LIMIT = 8000
NAME = re.compile(r"^[A-Za-z0-9._-]+$")
REPO = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")


class LinkError(ValueError):
    pass


def build(repo: str, branch: str, name: str, script: str) -> str:
    if not REPO.match(repo):
        raise LinkError(f"{repo!r} is not owner/repo. Example: you/dopamine-sensitivity")
    if not name or not NAME.match(name) or name in (".", ".."):
        raise LinkError(f"{name!r} is not an analysis name: use letters, digits, '.', '_' and '-'. "
                        "Example: 2026-11-26_mean-peak-current")
    path = f"analyses/{name}/run.py"
    url = (f"https://github.com/{repo}/new/{urllib.parse.quote(branch, safe='')}"
           f"?filename={urllib.parse.quote(path, safe='')}&value={urllib.parse.quote_plus(script)}")
    if len(url) > LIMIT:
        raise LinkError(f"the link would be {len(url):,} characters, over the 8,000 that work reliably "
                        f"(a script of about 6 KB). Shorten the script, or save it with Claude Code instead.")
    return url


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--branch", default="main")
    ap.add_argument("--name", required=True)
    ap.add_argument("--file", required=True, help="the script to save")
    a = ap.parse_args(argv)
    try:
        print(build(a.repo, a.branch, a.name, open(a.file, encoding="utf-8").read()))
    except LinkError as e:
        print(f"make_link: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
