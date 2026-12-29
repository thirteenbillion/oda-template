# Drafting and changing oda.yml

`oda.yml`, at the top of the repo, says how ODA runs the project. It is written once, at setup,
and changed rarely, like a `requirements.txt`. A run request only picks a profile and options;
it never rewrites `oda.yml`.

## A new pipeline, asked for in a chat

When someone asks in a chat for a repeatable pipeline ("rebuild the featureset and refit every
week"), choose between two shapes:

- **A saved analysis** (`bridge.md`), almost always: `analyses/<name>/run.py` holds the whole
  pipeline, any settings it needs sit beside it (for example `analyses/<name>/config.yml`, read
  with a path relative to the script), each run's results and exact script are kept, and a
  schedule makes it regular. A chat can create every one of those files, since each is a new file.
- **A profile** in `oda.yml`, when it should be one of the project's named pipelines, run from the
  Actions tab or on a schedule with results under `results/<profile>/`. A profile may have its own
  `command`, so a multi-step pipeline is a script (or a short chain, `python a.py ... && python
  b.py ...`) plus a `profiles:` entry:

  ```yaml
  profiles:
    sweep:
      command: python pipeline/sweep.py --data {data} --out {out} --config {config}
      config: configs/sweep.yml
  ```

  Without `command`, the profile uses `run.command`. The script and config are new files (a link
  works for each); the `profiles:` entry changes `oda.yml`, which a prefilled link cannot do. So in
  Claude Code, or with a write connector, commit all of them in one commit; in a read-only chat, give
  the links, then the exact lines to add to `oda.yml`, which they paste with the pencil icon.

## The rule for changes

When a request needs a change (a new data folder, another output saved, a longer timeout),
propose it: show the exact lines that change, say why, and on agreement commit `oda.yml` alone
with a message that says what changed and why. Never rewrite it quietly and never reformat parts
that are not changing. Keep the person's comments; if your change makes one untrue, update that
comment and say so. Check it before committing:
`oda validate oda.yml` (in Claude Code); it names any problem's field, what was expected and an
example. Then suggest a dry run to confirm the data patterns.

## Drafting a first one from a description

Ask what they run (the command), what data it reads and where, what it produces and which of it
is small enough to keep in the repo, and how long it takes. Then write it, explaining each part
in a comment they can read. A complete one:

```yaml
oda: 1                       # format version; leave as 1
name: dopamine-sensitivity   # a short label shown on runs

run:
  command: python analysis/run.py --data {data} --out {out} --config {config}
  python: "3.11"             # keep the quotes: unquoted 3.10 reads as 3.1
  timeout_minutes: 60        # optional: default 350 (the most); lower stops a stuck run sooner

profiles:                    # the first one is the default
  quick:
    config: configs/quick.yml
  full:
    config: configs/full.yml

data:
  source: drive              # drive | rclone (other storage) | repo | none
  include: ["**/*.csv"]      # which files to fetch; ** = any folders deep
  exclude: ["old_runs/**"]
  expect_files: [50, 5000]   # the run stops if it fetches fewer or more

outputs:
  commit: ["summary/**", "figures/*.png"]   # small files kept in the repo for good
  archive_exclude: ["**/*.npz"]             # bulky files a rerun can regenerate
```

What each placeholder in `command` becomes: `{data}` is the folder of fetched files, `{out}` the
folder where everything the run writes must go, `{config}` the profile's config file. The command
runs from a **read-only** copy of the repo: it must write to `{out}`, never into the repo.

### Choices that matter, and why

- **`data.include`**: fetch only what the analysis reads. Folders are often mostly files the code
  never opens (backgrounds, logs, old exports); excluding them cuts the fetch a lot.
- **Patterns are case-sensitive**: `*.txt` does not match `DATA.TXT`. Ask, or list both
  (`["**/*.txt", "**/*.TXT"]`), when file names come from an instrument.
- **`data.expect_files`**: always set it for Drive or other storage. A pattern that matches nothing (or everything)
  is then caught before the analysis, not after.
- **`outputs.commit`**: summaries, tables, a short report. Figures (PNG, PDF, SVG and the like)
  are committed whether or not it names them (`figures.md`). Everything committed stays
  in the repo's history forever, so the caps (25 MB a run, 50 MB a file) are tripwires for mistakes
  like `commit: ["**"]`. Bulky outputs go to the archive automatically.
- **`outputs.publish`**: folders a **successful** run keeps up to date in the repo, for a dataset the
  analysis maintains (`publish: [data]`): files the command writes to `{out}/data/` replace those in
  `data/`; nothing is deleted, and a failed run changes nothing. Not `.github`, `.oda`, `results` or
  `analyses`. Use it only for data other runs or people read from that folder; results go in `commit`.
- **`archive_exclude`**: only for files a rerun can recreate exactly, and only when the run is
  `locked`; otherwise leave them in the archive.
- **Profiles**: a cheap `quick` one for checking things work and a `full` one for real results.
  Find the setting that dominates cost (often one expensive method, not the data size) and make
  `quick` skip it.
- **`run.install`**: leave it out and ODA uses `uv.lock` if present (made by `oda init` or
  `oda lock`), else `requirements.txt`. A lock makes runs `locked`, the citable kind.
- **`lock`**: `manual` (they run `oda lock` after adding a package) or `auto` (ODA updates and
  commits `uv.lock` after a run; the default for web-only projects).
- **`run.setup`**: shell commands before the command, for things ODA does not install (R
  packages, a system tool). Runs with no secrets.
- **`run.private_libraries`**: their own private library repos, `["you/yourlib"]`, each set up
  with `oda library add you/yourlib` (a read-only deploy key) and listed in `pyproject.toml` as a
  git dependency, locked in `uv.lock`. Four per project, shared with `code_repos`.
- **`run.code_repos`**: their own repos of code that is **not** an installable package (loose
  scripts, a folder of modules). `["you/scripts"]` takes its latest commit on each run (recorded in
  the run record, and the run is `recorded`, not `locked`); `["you/scripts@<40-character commit>"]`
  always uses that version (`locked` runs). Set up with `oda code add you/scripts` (a read-only deploy
  key). In the command, its files are at `{code}/scripts/`, read-only, and its top-level Python files
  can be imported (`import fitlib`); a module under `src/` needs that folder added to `sys.path`.
- **`schedule`**: `daily`, `weekly` or a cron expression, written into the workflow by `oda init`
  (rerun `oda init` after changing it). Not available on web-only repos.
- **`dev: true`**: runs are exploratory and filed under `results/dev/`.

## Before the first real run: check the code for these

Unattended runs fail quietly in predictable ways. Look for each in their code:

- **Plots**: `plt.show()` does nothing without a display: no error, no file. Every figure needs
  `savefig` into `{out}`, then `plt.close()`.
- **Interactive prompts** (`input()`): nobody answers; ODA closes keyboard input, so they fail.
- **Hard-coded worker counts**: `n_jobs=8` on a 2-core runner is slower than serial. Use the
  `ODA_CORES` environment variable ODA sets.
- **Writing into the repo or a fixed path**: write under `{out}` (or `ODA_OUT`).
- **Values computed from whatever data is present** that the result then depends on: a baseline
  taken as the earliest file, a reference grid from the first file in sort order, a band from a
  percentile over the whole folder, an imputation value over all rows, a column set from what
  happened to be non-empty. With a staged subset these silently change every result. Fix them by
  computing them once, saving them in the outputs (or a committed file), and loading them in later
  runs, raising if the data disagrees.
- **Unpinned packages**: a minor version can move numbers. A `uv.lock` pins them.
