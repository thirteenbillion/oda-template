"""Schedule a saved analysis (or a profile) from a chat.

A schedule is the user's own small workflow file, `.github/workflows/schedule-<name>.yml`: a
cron, in UTC, that calls ODA's `oda-run.yml` with one analysis or one profile, plus a Run
workflow button. Deleting the file stops it. No file ODA generates is touched.

This one file is both `oda schedule` in the client and the oda skill's
`scripts/make_schedule.py` (a byte-identical copy), so it uses the standard library only.

    python make_schedule.py --repo you/project --name monthly-summary --cron "17 6 1 * *" \\
        --analysis 2026-11-28_summary

prints the prefilled GitHub link that saves it, how often it runs, and that times are UTC.
"""
import argparse
import calendar
import re
import sys
import urllib.parse

LIMIT = 8000                     # GitHub refuses links over 8,191 characters (as make_link.py)
NAME = re.compile(r"^[A-Za-z0-9._-]+$")
REPO = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
# The secrets oda-run.yml declares, passed by name (never `secrets: inherit`).
SECRETS = (["DATA_SA_KEY", "DATA_RCLONE_CONF", "DATA_FOLDER_ID"]
           + [f"DATA_FOLDER_ID_{i}" for i in range(2, 9)] + [f"LIB_KEY_{i}" for i in range(1, 5)])
FIELDS = [("minute", 0, 59), ("hour", 0, 23), ("day of month", 1, 31), ("month", 1, 12), ("day of week", 0, 7)]
EXAMPLE = 'Example: "17 6 1 * *" is 06:17 UTC on the 1st of each month; "17 6 * * 1" is every Monday'
REF_YEAR, REF_MONTH = 2026, 12   # the reference month runs are counted in (31 days)


class ScheduleError(ValueError):
    pass


def _field(text, name, lo, hi):
    out = set()
    for part in text.split(","):
        m = re.fullmatch(r"(\*|\d+(?:-\d+)?)(?:/(\d+))?", part)
        if not m:
            raise ScheduleError(f"the cron's {name} field is {text!r}. Expected: numbers, ranges like 1-5, lists "
                                f"like 6,18, steps like */6 or *, from {lo} to {hi}. {EXAMPLE}")
        rng, step = m.group(1), int(m.group(2) or 1)
        a, b = (lo, hi) if rng == "*" else (int(rng.split("-")[0]), int(rng.split("-")[-1]))
        if not (lo <= a <= b <= hi) or step < 1:
            raise ScheduleError(f"the cron's {name} field is {text!r}, outside {lo} to {hi}. {EXAMPLE}")
        out.update(range(a, b + 1, step))
    return out


def _parse(cron):
    parts = (cron or "").split()
    if len(parts) != 5:
        raise ScheduleError(f"the cron {cron!r} does not have five fields (minute, hour, day of month, month, "
                            f"day of week). {EXAMPLE}")
    sets = [_field(p, n, lo, hi) for p, (n, lo, hi) in zip(parts, FIELDS)]
    if 7 in sets[4]:
        sets[4] = (sets[4] - {7}) | {0}          # 7 and 0 are both Sunday
    return parts, sets


def runs_per_month(cron) -> int:
    """How many times the cron fires in the reference month (December 2026, 31 days)."""
    parts, (mins, hours, doms, months, dows) = _parse(cron)
    if REF_MONTH not in months:
        # A cron that skips December: its runs over a year, spread over twelve months.
        return round(sum(_day_runs(parts, mins, hours, doms, dows, REF_YEAR, m) for m in months) / 12)
    return _day_runs(parts, mins, hours, doms, dows, REF_YEAR, REF_MONTH)


def _day_runs(parts, mins, hours, doms, dows, year, month):
    days = 0
    for d in range(1, calendar.monthrange(year, month)[1] + 1):
        dow = (calendar.weekday(year, month, d) + 1) % 7        # cron: Sunday is 0
        dom_any, dow_any = parts[2] == "*", parts[4] == "*"
        if dom_any and dow_any:
            hit = True
        elif dom_any:
            hit = dow in dows
        elif dow_any:
            hit = d in doms
        else:
            hit = d in doms or dow in dows                       # cron's rule: either matches
        days += hit
    return days * len(mins) * len(hours)


def check_cron(cron) -> int:
    """The runs a month, or ScheduleError. More often than hourly is refused."""
    _, (mins, *_rest) = _parse(cron)
    if len(mins) > 1:
        raise ScheduleError(f"the cron {cron!r} runs more often than once an hour. Every run pays a few minutes "
                            "for fetching the data and saving the results, from 2,000 free minutes a month. "
                            f"Expected: one minute value, at most hourly. {EXAMPLE}")
    return runs_per_month(cron)


def _name(value, what):
    if not value or not NAME.match(value) or value in (".", "..") or ".." in value:
        raise ScheduleError(f"{value!r} is not a valid {what}: use letters, digits, '.', '_' and '-'. "
                            "Example: monthly-summary")
    return value


def path(name) -> str:
    return f".github/workflows/schedule-{_name(name, 'schedule name')}.yml"


def workflow(name, cron, analysis=None, profile=None) -> str:
    """The schedule file's text."""
    _name(name, "schedule name")
    if bool(analysis) == bool(profile):
        raise ScheduleError("a schedule runs one saved analysis or one profile. Expected: exactly one of them. "
                            "Example: --analysis 2026-11-28_summary")
    target = ("analysis", _name(analysis, "analysis name")) if analysis else ("profile", _name(profile, "profile name"))
    n = check_cron(cron)
    what = f"the saved analysis analyses/{target[1]}/" if analysis else f"the {target[1]} profile in oda.yml"
    secrets = "".join(f"      {s}: ${{{{ secrets.{s} }}}}\n" for s in SECRETS)
    return (f"# A schedule: runs {what} on this cron, about {n} time(s) a month.\n"
            "# Times are UTC. GitHub may start a scheduled run some minutes late.\n"
            "# This file is yours: edit the cron, or delete the file to stop the schedule.\n"
            "# Actions > this workflow > Run workflow runs it now.\n"
            "\n"
            f"name: \"Schedule: {name}\"\n"
            "on:\n"
            "  schedule:\n"
            f"    - cron: \"{cron.strip()}\"\n"
            "  workflow_dispatch:\n"
            "permissions: {}\n"
            "jobs:\n"
            "  run:\n"
            "    uses: ./.github/workflows/oda-run.yml\n"
            "    permissions:\n"
            "      contents: write\n"
            "      actions: write\n"
            "    with:\n"
            f"      {target[0]}: {target[1]}\n"
            "    secrets:\n" + secrets)


def link(repo, branch, name, text) -> str:
    if not REPO.match(repo or ""):
        raise ScheduleError(f"{repo!r} is not owner/repo. Example: you/dopamine-sensitivity")
    url = (f"https://github.com/{repo}/new/{urllib.parse.quote(branch, safe='')}"
           f"?filename={urllib.parse.quote(path(name), safe='')}&value={urllib.parse.quote_plus(text)}")
    if len(url) > LIMIT:
        raise ScheduleError(f"the link would be {len(url):,} characters, over the 8,000 that work reliably")
    return url


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Schedule a saved analysis or a profile.")
    ap.add_argument("--repo", help="owner/repo, to print the link that saves the file on GitHub")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--name", required=True, help="the schedule's name, e.g. monthly-summary")
    ap.add_argument("--cron", required=True, help='five fields, in UTC, e.g. "17 6 1 * *"')
    ap.add_argument("--analysis", help="a folder under analyses/ to run")
    ap.add_argument("--profile", help="a profile in oda.yml to run")
    ap.add_argument("--write", nargs="?", const=".",
                    help="write the file into this repo's root folder (default: the current folder) instead of printing a link")
    a = ap.parse_args(argv)
    try:
        text = workflow(a.name, a.cron, analysis=a.analysis, profile=a.profile)
        n = runs_per_month(a.cron)
        if a.write:
            import os
            dst = os.path.join(a.write, *path(a.name).split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            print(f"wrote {path(a.name)}: about {n} run(s) a month, times in UTC. Commit and push it.")
        elif a.repo:
            print(link(a.repo, a.branch, a.name, text))
            print(f"about {n} run(s) a month; times are UTC")
        else:
            print(text, end="")
    except ScheduleError as e:
        print(f"schedule: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
