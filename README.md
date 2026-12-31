# An ODA project

This repository runs your data analyses on GitHub's computers, unattended, with your data from
Google Drive, and saves the results here with a record of exactly what ran. You can set it up and
use it from a web browser, including on a phone.

## 1. Make your own copy

At the top of this page, choose **Use this template** > **Create a new repository**. Give it a
name, choose **Private**, and create it. Everything below happens in your new repository.

## 2. Connect your Drive data

You need a Google service account key file, and the service account's email shared on your Drive
folder as **Viewer**. To make them, once (if your data is sensitive, ask your IT first which
Google account should own this):

1. At console.cloud.google.com, create a project (any name).
2. **APIs & Services** > **Library** > **Google Drive API** > **Enable**. Without this step the
   service account cannot read Drive.
3. **IAM & Admin** > **Service accounts** > **Create service account**: any name, no roles, Done.
   Its email ends in `iam.gserviceaccount.com`.
4. Open it > **Keys** > **Add key** > **Create new key** > **JSON**. A small `.json` file
   downloads; keep it private. Make a new key for each project, so each can be revoked alone.
5. In Drive, share your data folder with that email as **Viewer**.

Then, in your repository:
**Settings** > **Secrets and variables** > **Actions** > **New repository secret**:

- `DATA_SA_KEY`: open the key file in a text editor and paste all of it.
- `DATA_FOLDER_ID`: your Drive folder's link (Share > Copy link), or just the part after
  `/folders/`. Either works.
- More folders: add `DATA_FOLDER_ID_2`, `DATA_FOLDER_ID_3`, and so on (up to `DATA_FOLDER_ID_8`),
  one folder each, every one shared with the service account as Viewer. With several folders,
  each folder's files appear under its own name.

ODA can only ever read the folders you list here and share with the service account. To stop it
reading one, unshare it, or delete its secret.

Your data is somewhere other than Google Drive? See section 5 instead of `DATA_SA_KEY`.

## 3. Check, then run

1. Open the **Actions** tab. If GitHub asks, allow workflows to run.
2. Choose **ODA** on the left, then **Run workflow**, tick **dry run**, and press the green
   **Run workflow** button. A dry run fetches your data and counts the files, but runs nothing;
   the run's summary page gives the count.
3. Then **Run workflow** again without dry run. It runs the small example analysis and saves its
   results in the `results/` folder of your repository: a figure, a summary, and
   `run_record.json`, which says exactly what ran.

## 4. Your own analyses

Ask a Claude chat with ODA's skill for an analysis. It writes a script and saves it as
`analyses/<name>/run.py` (the name starts with the date), either by committing it itself (with a GitHub connector that can
write) or by giving you a link that opens GitHub's "new file" page with the script filled in,
where you check it and press **Commit changes**. That commit starts the **ODA analyses** workflow
by itself: it runs the script on your data and commits what it wrote, with the exact script and
its run record, in `analyses/<name>/results/<date>_<run id>/`. One analysis runs per commit.
Never put data, keys or passwords in a link.

Tip: in claude.ai, make a **Project** for this repository (Projects, New project) with the
instructions "This project's ODA repository is <your username>/<this repo's name>. Use the oda skill,
read earlier analyses and run records from that repository with the GitHub connector, and save every
analysis and figure there." Chats started in that Project then know where everything is.

`lock: auto` keeps `uv.lock`, the exact list of package versions, up to date for you when an
analysis needs a new package. Larger files are kept as an archive on the run's page for 90 days.

To run an analysis regularly ("every Monday"), ask the chat to schedule it: it gives you one more
file to commit, `.github/workflows/schedule-<name>.yml`, which is yours. Delete it to stop the
schedule; in the Actions tab, **Run workflow** on it runs it at once. Times are in UTC.

The files under `.github/workflows/` and `.oda/` are ODA's own, generated: do not edit them
(a `schedule-*.yml` file is yours).

## 5. Data somewhere other than Google Drive

For OneDrive, Dropbox, Box, S3, SFTP and more: instead of `DATA_SA_KEY`, make an rclone remote
for it once on a computer (`rclone config`), run `rclone config show <its name>`, and paste all
of the output into a secret `DATA_RCLONE_CONF`. Put each folder's path in that storage (for example `Lab data/FSCV`) in `DATA_FOLDER_ID`, `DATA_FOLDER_ID_2` and so on, and
in `oda.yml` change `source: drive` to `source: rclone` (the pencil icon, then Commit changes).
Files only on your own computer cannot be reached from GitHub: put them in a folder that Google
Drive for desktop (or OneDrive or Dropbox) syncs.

