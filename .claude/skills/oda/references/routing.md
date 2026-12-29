# Here, or as a run?

Decide before doing anything: is this request chat-sized?

**Chat-sized: do it here.** A statistic, a trend, a figure, a filter, a comparison, one session's
raw traces, a question about a run that already finished (read its run record), a small
re-extraction. Seconds to a couple of minutes of computing.

**Not chat-sized: start a run.** A full model sweep, cross-validated selection over many
conditions, anything over the whole dataset that the project's cost model (or a measurement)
puts in the tens of minutes or more, anything that must be reproducible and saved. Say so at once
and offer the run, rather than starting here and timing out. Name the profile, roughly what it
costs in minutes if the project records that, and where the results will land
(`results/<profile>/...`).

**A preview.** If they want a feel for an expensive analysis now, run a cheap slice here (one
target, one seed, a subsample), label it plainly as a preview, and offer the full run.

**Results someone will rely on go through a run**, even when small: a run records the exact
code, data and software, and saves the outputs in the repo. A figure made only in chat cannot be
traced or rerun later. Say this when someone asks for a figure "for the paper".

## Which surface does what

| Surface | Can | Cannot |
|---|---|---|
| Claude Code on their computer | Everything: set up, change and commit files, start and follow runs, read results | |
| A claude.ai chat | Analyse attached files, read results a connector shows, draft `oda.yml` and scripts, give a link to start a run or to save a script (`bridge.md`) | Use their GitHub login, set secrets, run `oda` commands, start a run itself |
| Claude Code on the web (project repo attached) | Commit analyses, start runs and fetches (`using.md`), follow them, read results and attach figures | Set up ODA or set secrets (needs their computer) |
| The Run button (browser, phone) | Start a run with a profile, dry run, keep or dev, or a fetch of named files | Change files (they edit on the website instead) |

When a request needs a surface they are not on, say which one and what they would do there.
