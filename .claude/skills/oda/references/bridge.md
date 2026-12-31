# Saving a script from chat into the repo, which runs it

A commit that adds or changes `analyses/<name>/run.py` starts the **ODA analyses** workflow by
itself. It runs that script with the project's `oda.yml` settings (its data, packages and limits)
and commits the outputs, a copy of the exact `run.py` that ran, and `run_record.json` in
`analyses/<name>/results/<date>_<run id>/`. Use it for anything that should be saved and
rerunnable; an answer left only in the chat cannot be traced later. **Every figure made in a
chat goes this way too** (`figures.md`).

How the script gets committed depends on what this conversation can do:

- **Claude Code on their computer:** commit and push it yourself (`git add`, `git commit`, `git
  push`), with a message saying what the analysis is.
- **Claude Code on the web:** the same, to the session's own branch (a `claude/` branch). The push
  starts the run there, and when it ends ODA copies the analysis folder and that run's results onto
  the default branch by itself, so a later chat or schedule finds them; nothing needs merging. Read
  the results from your branch (`git pull`). If the run summary warns that the default branch
  refused the copy (a protected branch), tell them the results are on your branch and that merging
  it keeps them.
- **A claude.ai chat with a GitHub connector that can write files** (look at your tools: one that
  creates or updates a file in a repository): commit `analyses/<name>/run.py` yourself, to the
  default branch, with a clear message. That commit starts the run; no tap is needed. Say what you
  committed and where before you do it. Never commit anything else this way, and never ODA's own
  files (`.github/workflows/oda-*.yml`, `.oda/`).
- **A chat that can only read** (the built-in GitHub integration is read-only): give them the
  prefilled link below; they check it and press **Commit changes**.
- **A chat that cannot read the repo at all** (no connector, nothing attached): say so first, and
  write nothing yet. A script written blind has to guess which file holds the data and what its
  columns mean, and a wrong guess still produces a plausible figure. Tell them how to give you
  access: turn the GitHub connector on in this chat, or attach `oda.yml` and a sample of the data.

Whatever the route, read the project before writing an analysis (`oda.yml`, the run script or
earlier results, a sample of the data) and check the request fits what is there. Check that the
packages the script imports are in the project's environment (the file `run.install` names, such
as `uv.lock` or `requirements.txt`): a figure needs matplotlib. If one is missing, say so before
committing, and offer to add it there; a run without it fails at the import. If they ask for
something over time and the data has no time, say what the data does have and ask; never plot
against row order as if it were time.

It needs a repo whose ODA copies include `.github/workflows/oda-analyses.yml` (set up by
`oda init` or the template). If it is missing, the commit just saves the file.

## The whole request in one reply (with a connector that can write)

When the conversation has a GitHub connector that can write files and see Actions runs, do the
whole request in one reply, so the person gets the answer (and on a phone, the Claude app's
notification) without tapping anything:

1. Say in one line what you are about to commit and that you will wait for the run.
2. Commit `analyses/<name>/run.py` (and any new config beside it) in one commit.
3. Find the **ODA analyses** run for that commit with the connector's Actions tools. Wait for it in
   this same reply: between checks, pause about a minute with your code tool (`time.sleep(60)`);
   never check in a tight loop. Stop waiting after about 20 minutes.
4. When it ends, report as below, with each figure attached (redrawn, see "Figures as attachments")
   and the script as a file to download (you wrote it; create it in your code tool).
5. If it is still running when you stop waiting, say so plainly, with the run's link and the folder
   its results will land in; any later chat can pick them up from the repo.

Not yet measured: how long one reply can wait, and whether the connector returns
images. Without a write connector, use the link (below) and tell them to come back to this chat, or
any chat, once the Actions tab shows the run finished.

Never ask for, or accept, a token to do this instead. A token in a chat was the old route and is
retired.

## Scheduling it

When they want an analysis to run regularly ("every Monday", "on the 1st of each month"), save
the analysis first, as above, then a **schedule**: their own small file,
`.github/workflows/schedule-<name>.yml`, which runs that analysis folder on a cron. Each run's
results land in a new `results/<date>_<run id>/` beside the earlier ones. A profile in `oda.yml`
can be scheduled the same way.

1. Turn their words into a cron, **in UTC** (GitHub has no time zones for schedules): say the
   local time it means. Use a minute that is not 0 or 30 (GitHub delays those busy minutes):
   "06:17 UTC on the 1st" is `17 6 1 * *`, "Mondays" is `17 6 * * 1`. More often than hourly is
   refused: every run pays a few minutes for fetching and saving, from 2,000 free minutes a month.
2. Make the file with the skill's `scripts/make_schedule.py` (never by hand, so the secrets and
   permissions are right):
   `python scripts/make_schedule.py --repo <owner>/<repo> --name <short-name> --cron "17 6 1 * *" --analysis <YYYY-MM-DD>_<short-name>`
   (or `--profile <name>`). It prints the prefilled link and how many runs a month that is; say
   that number, and roughly what it costs in minutes if the analysis is slow.
3. Commit it the same way as `run.py`: yourself in Claude Code (`oda schedule` with the same
   options writes it into the repo), with a write connector if it may create files under
   `.github/workflows/` (GitHub may refuse that; then give the link), or the link for them to
   **Commit changes**.
4. Tell them: it runs on the cron from now on; **Actions > Schedule: <name> > Run workflow** runs it
   at once; deleting the file stops it. The schedule runs the analysis as it is on the default
   branch each time, so a later change to its `run.py` is picked up.

Not yet measured on GitHub: creating the file through the link, and how late GitHub starts
it. If a schedule seems not to fire, look at the Actions tab before anything else.

## Figures as attachments (no token)

You cannot copy a figure's PNG from their private repo into your workspace, but you can read text.
Every figure the script saves with `save(..., data=rows)` has its numbers beside it,
`<name>.data.csv`, committed with it. So, after a run:

1. Read `<name>.data.csv` from the results folder with the connector. If it is over about 50 KB,
   skip to step 4 for that figure: copying a big table through the chat is slow and error-prone.
2. In your code tool, write `run.py` (you have it) and the table, exactly as read, then run
   `python run.py --replot <folder with the table> --out <folder>` (scripts from the template have
   this). Use the skill's `fonts/` folder, `ODA_FONTS=<skill folder>/fonts` (in a project repo,
   `ODA_FONTS=.oda/src/oda/fonts`), so the font matches.
3. Attach the PNG and PDF it makes. Say in one line that they are redrawn from the committed numbers
   with the same code, and that the committed figure (link) is the record.
4. Otherwise, or if anything differs, give the links to the committed PNG and PDF instead.

## Finding the repo in a new chat

A new chat continues earlier work from the repo alone. If a Claude Project's instructions name the
repo, use it. If not, and the person does not say, use the connector to list their repos and look
for ones with `oda.yml` at the top; if there is one, say which you are using; if several, ask. Then
read `analyses/` and the newest run records before writing anything new.

## Reporting back

When the run has finished (the Actions tab, or the results folder appearing): read its
`run_record.json` first (`using.md`), then say plainly whether it worked, what it found, and any
warning that matters. Attach each figure (redrawn, above) or show it, give the links to its PNG and PDF
and to `run.py` in that results folder, and the link to the folder itself. If it failed, say at
which job and why, from the record and the log.

## One folder per question

A new question gets a new folder, `analyses/<YYYY-MM-DD>_<short-name>/`. A follow-up or tweak to the
same question (another colour, a different subset, a fixed bug) changes that folder's `run.py`:
the commit starts a new run, whose results land in a new `results/<date>_<run id>/` beside the
earlier ones, which stay. Before writing, look in `analyses/` (and the earlier results' run
records) for the question they are continuing.

## Writing the script

ODA runs it as `python run.py --data <folder> --out <folder>` from inside `analyses/<name>/`:

- Read the project's data from `--data` (the files `oda.yml`'s `data` settings fetched, in the same
  folder layout as in their storage or the repo; with several Drive folders, each folder's files are under
  `<folder name>/`, named after the Drive folder or the last part of its path). The newest run record's `inputs.files` lists every path. Never a path on
  their computer.
- Start from the skill's `scripts/analysis_template.py`: it keeps the work (`analyse`) apart from
  the drawing (`plot_<name>`, from its table only), saves each figure with its table, and has
  `--replot`, which is what lets a chat attach the figures afterwards. Figures: `figures.md`
  (Nature's style; a PNG and a PDF of each, and `data=` with the rows plotted).
- Write every output into `--out`: tables, figures (`savefig`, never only `plt.show()`), a short
  `summary.md`. Everything written there is committed, so keep it small (no big arrays).
- Use only packages the project already installs (in its `pyproject.toml` or `uv.lock`), or the
  standard library. A package it lacks makes the run fail at the import.
- Keep it short: the link holds about 6 KB of script.

## Building the link

If you can run code, use the skill's `scripts/make_link.py`:

```
python scripts/make_link.py --repo <owner>/<repo> --branch main --name <YYYY-MM-DD>_<short-name> --file run.py
```

It prints the link, or refuses with the reason: a link over 8,000 characters (GitHub refuses
over 8,191, and the last stretch is unreliable), or a name with characters other than letters,
digits, `.`, `_` and `-`. If it refuses for length, shorten the script or say it needs Claude Code.

Without code execution, build it by hand: `https://github.com/<owner>/<repo>/new/<branch>?filename=analyses%2F<name>%2Frun.py&value=<script>`,
with the script URL-encoded and spaces as `+`. Measured to work in a desktop browser, a phone
browser and the GitHub mobile app.

## What to tell them

1. Open the link, check the file name and that the script's **last line** is there (a cut link
   loses the end), then **Commit changes** to the default branch.
2. The **Actions** tab shows an **ODA analyses** run within a minute; it takes a few minutes.
3. The results appear in `analyses/<name>/results/<date>_<run id>/`, with `run_record.json`.
   They can attach that record (or a figure) back to the chat for you to read.

One analysis runs per commit. Never put data, keys or anything secret in a link: links land in
browser history.
