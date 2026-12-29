# Using ODA: runs, results, run records, and analysis in chat

## Starting a run

| From | How |
|---|---|
| Browser or phone | Repo > **Actions** > **ODA** > **Run workflow**; pick a profile (blank = the first in `oda.yml`); tick **dry run** to only fetch and count, **keep** to also save the archive permanently, **dev** to mark it exploratory |
| Claude Code | `oda run quick` (or another profile), `--dry-run`, `--keep`, `--dev`; it prints the run id and link. `oda wait` follows the latest run to the end and prints its record's summary |

**Say a run has started only when you have seen it start**: `oda run` printed its id and link, or
the person saw it on the Actions tab. If you could not run the command, say plainly that nothing
has started yet and what they need to press. For someone about to leave, a false "it's running"
is the worst mistake you can make.
| A chat without Claude Code | Give them the link `https://github.com/<owner>/<repo>/actions/workflows/oda-run.yml` and say which button to press |

Start with the cheap profile (`quick`) when anything changed and the person can wait for it;
run `full` once it is green. Weigh their time: if they are about to leave, launch what they asked
for, unless a check is quick, is measured, and fits the time they have (say how long it takes).
Never make them wait on a check of guessed length before a run they need started.

Before a long run, check `run.timeout_minutes` against how long it takes (on GitHub's 2 cores it
can be slower than a laptop). Leave margin. Up to 350 minutes works: GitHub stops any job at 360,
so ODA stops the command at 350 to leave time to save its outputs (a higher value is cut to 350,
with a warning). A job that needs longer must be split, for example into profiles. A run that
hits the timeout is marked `timeout`, and **whatever it had written so far is still kept** (in the
archive, and committed if it matches `outputs.commit`).
Every run costs GitHub minutes (2,000 free a month for private repos); a run is billed for its
three jobs, usually a few minutes plus the analysis itself.

## Following a run

`oda status` lists recent runs; `oda status <id>` shows each job and, once finished, the record's
summary. `oda wait [<id>]` exits 0 if the run succeeded, 1 otherwise. A run has three jobs:
**stage** (fetches data, holds the secrets, runs only ODA's code), **analyze** (runs their code,
with no secrets), **record** (writes the run record, commits small results, archives the rest).
Record always runs, so even a failed or timed-out run leaves a record and whatever it had written.

## Where results are

- **Committed** to the repo, permanently: `results/<profile>/<date>_<run id>/` (or `results/dev/...`),
  holding `run_record.json` and the files matching `outputs.commit`. Viewable on GitHub, figures
  included. `git pull` brings them to a computer.
- **Archived**: everything else the run wrote, as an artifact on the run's page, for
  `retention_days` (at most 90). `oda fetch <id>` downloads it to `oda-runs/<id>/`.
- **Kept**: with `keep`, the archive is also attached to a GitHub Release `run-<id>`, permanently.
- **Published**: with `outputs.publish`, a successful run also updates those folders of the repo
  (for example `data/`); the record's `outputs.published` lists each file.
- **Not saved**: files matching `outputs.archive_exclude`, by design.

## Reading a run record

Read `run_record.json` before answering any question about a run. The fields that answer most
questions:

| Field | Tells you |
|---|---|
| `status`, `exit_code` | `success`, `failed`, `timeout` or `cancelled`, and the command's exit code (`null` if it never ran, for example after a failed install) |
| `run.id`, `run.url`, `run.triggered_by` | Which run, its page, who started it |
| `repo.commit` | The exact version of their code |
| `profile.name`, `profile.config_text` | Which settings, with the config copied in full |
| `reproducibility.label`, `.reason` | `locked` (exact software, citable with the commit), `recorded` (versions listed, not pinned: fine for exploring, lock before reporting), `dev` (exploratory or moving code: don't cite) |
| `packages` | Every installed package and version, and where it came from |
| `private_libraries` | Private library repos and the commits used |
| `inputs.count`, `.total_bytes`, `.files` | How many files were analysed, with a fingerprint of each |
| `outputs.committed`, `.archive`, `.release` | What was saved where, with sizes and fingerprints, and when the archive expires |
| `timings` | Seconds per job and for the command |
| `warnings` | Read every one: `packages_changed` (software changed since the last run of this profile: compare numbers with care), `install_failed`, `setup_failed`, `lock_updated`, `publish_skipped` (the run did not succeed, so `outputs.publish` folders were left as they were), `publish_refused` (a publish folder in the repo is a link), `commit_cap_exceeded`, `large_committed_file`, `no_output_files` (often a `plt.show()` that should be `savefig`), `reserved_name` |

Answer in their terms: what ran, on which data and code, whether it worked, what it produced,
and anything a warning means for how far to trust the numbers. Say when you could not check
something.

## When a run fails

Read the record's `status`, `exit_code` and `warnings`, then the failed job's log on the run page.

- **stage failed**: usually setup. `oda.yml` invalid (the log names the field, expected value and
  an example), a missing secret, a Drive folder not shared with the service account, or
  `expect_files` outside the range. Nothing of theirs ran.
- **analyze failed before the command**: install (`install_failed`: a stale `uv.lock`, fixed with
  `oda lock` and a commit, or `lock: auto`) or `run.setup` (`setup_failed`).
- **analyze failed in the command**: their code raised. The partial outputs are in the archive and
  the committed results; fix the code, rerun `quick`.
- **timeout**: `run.timeout_minutes` was reached; whatever was written is kept.

## Analysis in chat

For a quick look at their data (routing.md says when), work here:

- **Get the data in** the cheapest way: an attached file first (best on a phone), the repo's
  committed results or data if you have the checkout, a file they download and attach, or a
  **fetch** (next section) for files that are only in their data folder. Never pull
  bulk data through a storage connector: it goes through the conversation's context. A share link
  is not a file path; ask them to download and attach.
- **Use the project's own library** if it has one (`pip install <package>`), and say which version
  you used. Don't hand-roll a parser for an instrument export it already reads. A plot with no
  preset is a few lines of matplotlib on top of its dataframes: combining is the intended use.
- **Protect the statistics.** Anything a fitted model uses (imputation values, scaling, thresholds)
  comes from training rows only. Values derived from the whole dataset (a baseline, a reference
  grid, a band) make results depend on which subset is present: load the project's persisted
  values, or say the result is subset-dependent. Time series need forward-chained splits. A
  descriptive plot needs none of this; a predictive claim needs all of it. Say which you made.
- **Figures follow `figures.md`** (Nature's style; a PNG and a PDF of each), saved to files,
  never only `plt.show()`, which silently does nothing without a display.
- **Ask only what changes the answer**: which subset, relative to which baseline, pooled or per
  unit, which dataset version. One round of questions; state any other assumption inline.
- **Report like a colleague**: answer first, then caveats; measured versus inferred; say when a
  result is weaker than hoped, or when the person's premise is wrong, before answering.

## Fetching files from the data folder into the chat

When the analysis needs files that are only in their Drive (or rclone) folder, such as one
session's raw exports or a stabilization file the project never stages, **fetch** them. A fetch
is an ODA run that copies exactly the named files, as they are, and attaches them to a release
`run-<id>`; nothing of the project's runs, nothing enters git history, and release files count
against no storage quota. The run record goes to `results/fetch/<date>_<id>/` with every file's
fingerprint. Do it for them; they never leave the chat.

Write the patterns from the folder's layout, relative to the data folder (with several folders,
each folder's name comes first): `*` stays within one folder, `**` crosses folders, separated by
spaces, for example `20260915_signal/3-1_* 20260915_signal/notes.txt`. If you do not know the
layout, read the latest run record's `inputs.files` paths; a fetch that matches nothing fails in
a minute and lists the folder's top level. A fetch takes at most 1,000 files and 1,000 MB.

| Where you are | How |
|---|---|
| Claude Code with the `oda` client | `oda fetch --files "<patterns>"`: starts the run, waits, unzips into `oda-runs/<id>/` |
| Claude Code on the web (no client) | `python .claude/skills/oda/scripts/fetch_files.py --repo <owner/repo> "<patterns>"` (only `gh api`; same result) |
| A chat with no repo access | They open **Actions > ODA > Run workflow**, paste the patterns into **Fetch only**, and attach the files from the release `run-<id>` here |

It takes about two minutes. Say it has started only when the command printed the run id.

**Fetch, or run where the files are?** A fetch is for looking: plots of a few sessions, checking
a file, a small re-extraction. Bringing files here costs a download and this sandbox's limited
cores and time. Anything over many files or that someone will rely on should be a run instead
(`analyses/<name>/run.py`, `bridge.md`), which reads the files where stage put them and records
what it did. This chat cannot read the folder directly: the folder's key exists only in GitHub's
secrets and reaches only stage, by design, and a storage connector pulls files through the
conversation's context, which large raw files (tens of MB each) do not fit.
