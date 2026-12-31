---
name: oda
description: >-
  Unattended data analysis on GitHub Actions with ODA (online data analysis), for researchers who
  are often not programmers. Use this whenever someone wants to set up ODA for a project, run an
  analysis on GitHub's computers or in the cloud, launch a job from their phone or a browser,
  check on or read the results of a run, understand a run_record.json, change what a run fetches
  or saves (oda.yml), add a data folder (Google Drive or other storage), add a private library,
  schedule an analysis to run regularly, or asks whether an analysis should run here in chat or
  as a job. Also use it for quick in-chat analyses of a lab
  dataset and for figures, and when someone says a job "takes hours" or wants results waiting in
  the morning. Use it even when they don't say "ODA": a repo with an oda.yml, a results/ folder
  with run_record.json, or a question about the Actions tab's ODA workflow all mean this skill.
---

# ODA: unattended analysis on GitHub Actions

ODA runs a person's own analysis code on GitHub's computers, with data fetched from Google
Drive, another storage service through rclone, or the repo itself, and saves results back into their repo with a run record
that says exactly what ran. Runs start from a Run button (browser or phone), from the `oda`
command, or from you. The people using this are mostly researchers, not programmers: say
plainly what you are doing and why, and do the typing for them where you can.

## The one rule everything follows

**You never hold a long job.** You start a run, GitHub runs it, and you (or a later session)
read the run record. A full analysis does not run in this conversation: a chat sandbox is
single-core and time-limited and fails slowly and confusingly. A quick look at data does
(read `references/routing.md` when unsure which a request is).

## Know where you are, because it decides what you can do

- **Claude Code on the person's own computer** (a terminal, their files, their `gh` login):
  you can do route 1 for them: install the client, run `oda init`, `oda run`, `oda wait`,
  read results from the repo, and commit changes to `oda.yml`.
- **Claude Code on the web, in a session with the project repo attached** (a cloud container with
  a clone and GitHub access through Claude's GitHub app): you can commit `analyses/<name>/run.py`
  with git to the session's branch (ODA copies the analysis and its results onto the default
  branch when the run ends), wait for the run with your GitHub tools, pull, and attach the
  committed figure files themselves, and fetch files from their data folder (`scripts/fetch_files.py`). Setup still needs their own computer (their key file, `oda init`).
- **A claude.ai chat, or any other cloud session** (no access to their computer): you cannot use
  their GitHub login or their key file, and must never ask for a token. You can draft files,
  read results they attach or that a connector shows you, walk them through the web-only
  route, and hand them a prefilled link to save a script (`references/bridge.md`). If you cannot
  read the repo at all, say so and ask for access before writing any analysis.

## Which reference to read

| The person wants to | Read |
|---|---|
| Set ODA up, for themselves (Google Cloud) or for a project; fix a setup error | `references/setup.md` |
| Start a run, check on it, get results, or understand a run record; fetch raw files from their data folder into this chat | `references/using.md` |
| Decide between a quick answer here and a run; or analyse data in chat | `references/routing.md` |
| Draft or change `oda.yml` or a config; add a data folder, an output, a library | `references/authoring.md` |
| Save a script from chat into their repo, which runs it; schedule it; report a run's results | `references/bridge.md` |
| Make or style a figure (Nature's style is the default) | `references/figures.md` |

Read only the one you need; most requests need one.

## Rules that protect the person

- **No personal access tokens, ever.** Not asked for, accepted, stored or printed. GitHub access
  is the person's own `gh auth login` (route 1) or their own browser (route 2). If a token
  appears in the conversation, tell them to revoke it.
- **Secrets go to GitHub only.** The Drive key reaches GitHub through `oda init --key <file>`
  (which sends it on standard input) or the person pasting it into Settings. Never read, print,
  or copy a key file's contents yourself, and never put a secret on a command line.
- **`oda.yml` changes are visible commits.** Propose the change, show the diff, say why, and
  commit it with a message that says what changed. Never rewrite it quietly, and never edit the
  generated files under `.github/workflows/oda-*.yml` or `.oda/` (regenerate with `oda init`).
- **Measure before designing.** When someone says a job "takes hours", find out where the time
  goes before building anything (`references/setup.md`, "Before building").

## Reporting back

Never say something happened (a commit, a push, a run started) unless you saw it happen. Lead with the answer. Say which numbers are measured and which are inferred. Name the run (its
id and link), the commit, and the reproducibility label when you report a result. A negative
or weaker-than-hoped finding is a finding: say so plainly rather than presenting the flattering
reading. When a project carries its own context file (`CLAUDE.md`, a README beside its data, a
cost model), read it before analysing: project facts live there, not in this skill.
