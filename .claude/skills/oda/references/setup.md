# Setting up ODA

Setup has two parts: **once per person** (a Google service account, about 20 minutes, once ever)
and **once per project** (about 10 minutes). Budget 30 minutes the first time. Walk the person
through one step at a time and wait for them to finish each; they are often not programmers.

## Before building: measure

If someone wants ODA because a job "takes hours", find out where the time goes first. Remembered
durations are usually wrong, and wrong in ways that change the design:

- Time one representative unit of work on a known machine. Split compute from file I/O: reading
  or writing many small files on a synced or network folder (Drive, OneDrive, Dropbox) can cost a
  noticeable fraction of a second per file (one lab measured about 0.25 s), which can dwarf the
  computing. Measure theirs rather than quoting that figure.
- Count the data the analysis actually reads, not what the folder holds. Folders are often
  mostly files the code never opens; `data.include` should fetch only what is read.
- GitHub's standard runner has 2 cores and 7 GB, a 6-hour limit per job, and 2,000 free minutes a
  month for private repos. Check the measured job fits before promising it will.

Say which numbers you measured and which you assumed.

Also ask, once: **is the data sensitive** (human subjects, an IRB protocol, a data-use agreement)?
ODA copies the staged files to GitHub's computers for the run and keeps them for at most a day,
and commits results to the (private) repo. If the data is covered by an agreement, they should
check it allows that before going further.

## Once per person: a Google service account

ODA reads Drive data as a **service account**: a robot Google identity that can only read the
folders shared with it. It has no access to anything else. **Give all six steps, in order:**
skipping step 3 is the commonest mistake, and the first dry run then fails at staging.

1. **Pick the Google account that owns it.** If the data is sensitive or the institution has rules
   for cloud services, ask its IT first: many offer Google Cloud projects under the institution's
   account. Otherwise, university accounts often cannot create Cloud projects, and a personal
   Google account works for data that is not sensitive; its service account can still read
   university Drive folders once they are shared with it.
2. Go to <https://console.cloud.google.com> and create a project (any name, for example `oda`).
3. **Turn on the Drive API** for the project: in the search bar, open **APIs & Services** >
   **Library**, find **Google Drive API**, press **Enable**. Without this, the service account
   cannot read Drive at all.
4. **IAM & Admin** > **Service accounts** > **Create service account**. Any name. It needs **no
   roles**: skip the optional steps and press **Done**.
5. Note its email address, ending in `iam.gserviceaccount.com`. Data folders get shared with it.
6. For **each project**, make a separate key, so one project's key can be revoked alone: open the
   service account > **Keys** > **Add key** > **Create new key** > **JSON**. A small `.json` file
   downloads. Keep it private; it is deleted after the project's setup stores it. Google never lets
   it be downloaded again, but a new one can be made any time.

## Once per project, first in Drive

Share the data folder with the service account's email as **Viewer** (Share > add the email >
Viewer > Send). With a personal account's service account, Drive warns that the email is outside
the organisation: that is expected, and the point at which an institution's own rules apply. Copy
the folder's link.

If the analysis needs no data, skip Drive entirely: the project starts with `data.source: none`.

## Data somewhere other than Google Drive

Drive is the recommended route: the service account can only read, and needs no login to keep
alive. For data elsewhere, ODA reads **one rclone remote** (`data.source: rclone`): OneDrive,
Dropbox, Box, S3 and S3-like buckets, SFTP, WebDAV, iCloud Drive and about 70 more. The remote's
settings, one section as `rclone config show <name>` prints it, become the secret
`DATA_RCLONE_CONF`; the folders to read are paths in it (`Lab data/FSCV`, or `/` for all of it),
in `DATA_FOLDER_ID`, `DATA_FOLDER_ID_2`, ...

By service:

| Where the data is | Works? | What to choose in `rclone config` (n, then a short name) |
|---|---|---|
| **Google Drive** | yes (the main route) | Not rclone: use the service account and `oda init --key` |
| **OneDrive** (personal, or work or school) | yes | Storage `onedrive`; leave client id and secret blank; region `global`; say **y** to advanced config only to set `access_scopes` to the read-only choice (`Files.Read Files.Read.All Sites.Read.All offline_access`); log in in the browser; pick the drive. A university account may need IT to approve rclone. GitHub cannot save its renewed login, so it likely needs renewing about 90 days after setup |
| **Dropbox** | yes | Storage `dropbox`; leave client id and secret blank; log in in the browser. The login can write; ODA never does |
| **Box** | only with an app your Box administrator approves | A personal Box login renews itself once per use and GitHub cannot save the renewal, so it likely fails after the first run (`oda init` warns). With an approved app: storage `box`, its client id and secret, `box_sub_type = enterprise`, `client_credentials = true`. Otherwise copy the data to Google Drive |
| **iCloud Drive** | possible, not recommended | On their Mac, turn on **Access iCloud Data on the Web** (System Settings, their name, iCloud). Storage `iclouddrive`, Apple ID, password, then the code Apple sends. The secret then holds your Apple ID password, and Apple ends the sign-in after 30 days, so runs fail monthly until you sign in again (`oda init` warns) |
| **Only on your computer** | no | Install **Google Drive for desktop**, sign in, and move the data folder into **My Drive** on the computer (Windows: File Explorer, the Google Drive drive such as `G:`; Mac: Finder, Google Drive under Locations); it then syncs by itself; share it with the service account; use the Google Drive route |
| **Obsidian** | through the folder that holds the vault | A vault is a folder. On a computer, move the vault (or just its data) into a Google Drive for desktop, OneDrive or Dropbox folder and use that route. A vault kept only in iCloud for an iPhone: keep the data files in Google Drive instead and link to them from your notes |

Making the remote needs **rclone on their computer once**, because most services log in through
a browser there (Windows, in PowerShell: `winget install Rclone.Rclone`; macOS, in the Terminal app:
`brew install rclone`, after installing Homebrew from brew.sh if `brew` is not found), then a new
terminal window. In that terminal: `rclone config`, **n** (new remote), a short name such as `labonedrive`, the
service, and its login. Where the service offers it, choose **read-only** access (S3: a key whose
policy allows only List and Get; OneDrive and Dropbox logins can usually write, though ODA never
does). Check it with `rclone lsd labonedrive:`. Then, by route:

- **Claude Code (route 1):** they run `rclone config` themselves, in their own PowerShell or
  Terminal window (it logs in through their browser, and iCloud's password prompt needs a real
  keyboard); then, in the new project repo, you run `oda init --remote labonedrive` with the folder
  paths in `ODA_FOLDER_ID`, one per line (your shell has no keyboard, so the prompt would get
  nothing): `ODA_FOLDER_ID="Lab data/FSCV" oda init --remote labonedrive` (PowerShell:
  `$env:ODA_FOLDER_ID="Lab data/FSCV"; oda init --remote labonedrive`). It reads the remote from
  their rclone itself; the settings never pass through you (never `cat` or show the rclone config).
- **Terminal:** the same command, typed by them.
- **GitHub's website only (route 2):** after making the repo from the template, they run
  `rclone config show labonedrive | Set-Clipboard` (PowerShell) or `rclone config show labonedrive
  | pbcopy` (Mac Terminal), which copies it without showing it, and paste it into a new secret
  `DATA_RCLONE_CONF`, put each folder path in `DATA_FOLDER_ID` (and `_2` ...), and change
  `source: drive` to `source: rclone` in `oda.yml` (pencil icon, commit). For S3, SFTP or WebDAV
  they can instead type the section by hand from rclone's page for that service, with no rclone
  installed: for example `[lab]`, `type = s3`, `provider = AWS`, `access_key_id = ...`,
  `secret_access_key = ...`, `region = ...`.

Then the dry run, as for Drive. Logins other than Drive's service account can expire (OneDrive's
likely about 90 days after setup, iCloud's after 30); the dry run then fails at staging, and making the remote again (or
`rclone config reconnect labonedrive:`) and storing it again renews it. None of these services is
measured on GitHub's runners yet: say so if they rely on one.

**What GitHub's computers cannot reach, and the workaround.** A run happens in a data centre, so
it reads only from services that answer over the internet to a program with a stored login.

- **Files only on their laptop or lab PC:** nothing answers when the computer is asleep or behind a
  home or university network. Workaround (best): move or export the data into a folder that the
  **Google Drive for desktop** app (or OneDrive's or Dropbox's) syncs, then share that folder as
  usual. New files then reach ODA without anyone doing anything.
- **iCloud Drive:** reachable through rclone's `iclouddrive`, but **not recommended**: the remote
  holds their Apple ID password (in rclone's reversible form) and a sign-in that Apple ends after
  30 days, so it fails monthly until they sign in again (with Advanced Data Protection on, each
  sign-in also needs an approval on their iPhone or Mac). Workaround: on a Mac, keep the data in a Google Drive for desktop folder instead.
- **Obsidian:** a vault is just a folder of files on their devices, and Obsidian Sync has no way
  in for other programs. Workaround: keep the vault (or the part with data) inside a folder that
  Google Drive for desktop, OneDrive or Dropbox syncs.
- **Anything behind a university VPN or on a lab server without internet access:** ask for an SFTP
  or WebDAV address reachable from outside, or copy the data to Drive.
- **Small data (a few MB):** commit it to the repo and use `data.source: repo`.

## Route 1: Claude Code on their computer (recommended)

You do most of this. They need a GitHub account and git. The project needs a new, empty,
**private** repo: once `gh` is installed and logged in (step 1), you can create it with
`gh repo create <name> --private --clone` after agreeing the name with them, or they can make
one on github.com (**New**, **Private**). Then, in their terminal:

1. Install GitHub's command-line tool and log in. This opens a browser; no token is typed.
   - Windows: `winget install --id GitHub.cli`; macOS: `brew install gh`; Linux: the package
     manager's `gh`.
   - `gh auth login` (GitHub.com, browser login), then `gh auth setup-git`, which lets git (and uv,
     fetching a private library) use that same login, so no password or token is ever typed.
2. Install uv, which installs Python and the client: Windows `winget install --id astral-sh.uv`,
   macOS or Linux `curl -LsSf https://astral.sh/uv/install.sh | sh`.
3. Install the client: `uv tool install odaflow` (it installs the `oda` command). If `oda` is
   then "not found", run `uv tool update-shell` and
   open a new terminal.
4. Clone the repo and run init inside it:
   `gh repo clone you/yourproject`, then in that folder `oda init --key "<path to the key file>"`.
   It asks for the Drive folder's link (hidden as they type in most terminals; a folder ID alone
   gives no access, so it does not matter where it shows), then for another, until Enter: up to
   eight folders, stored as `DATA_FOLDER_ID`, `DATA_FOLDER_ID_2`, ... Each must be shared with the
   service account's email as Viewer.
   When **you** run it (your shell has no keyboard, so the prompt would get nothing), ask them for
   the folder links in the chat (a link alone gives no access) and pass them in `ODA_FOLDER_ID`,
   one per line: `ODA_FOLDER_ID="<link>" oda init --key "<path>"` (PowerShell:
   `$env:ODA_FOLDER_ID="<link>"; oda init --key "<path>"`).

**The key file: ask for its location, never its contents.** `oda init` reads the file itself and
sends it to GitHub on standard input; you only pass the path. Do not open, read, print or copy it.
If they would rather you never touch their files at all, give them the one command to run in their
own terminal, `oda init --paste-key`: it asks them to paste the key file's contents at a hidden
prompt (open the file in a text editor, select all, copy, paste, Enter), then the folders, also
hidden. Continue once they say it finished. Never ask them to paste the key into the chat.

`oda init` checks everything before writing anything, then: writes ODA's workflows and code
(generated; never edited by hand), a starter project if there is no `oda.yml` yet, a Dependabot
config, and the lock; stores the key and folder ID as repository secrets; commits, pushes, and
starts a **dry run** (fetches the data and counts the files, runs nothing). Follow it with
`oda wait`. Then delete the key file.

ODA sets up only in a **new, empty** private repo (`oda init` refuses one that already holds files).
If they want code from an existing repo, set up a new project repo and bring the code in as a private
library (`references/authoring.md`, `run.private_libraries`) or by copying the files in.

Setup needs nothing about their analysis: init writes a small example that runs with no data, and
that green run is the end of setup. Their own analysis is the next, separate step
(`references/authoring.md`); do not ask about it during setup.

### When route 1 goes wrong

| What they see | Cause and fix |
|---|---|
| `--key: there is no file at C:Users...` in Git Bash | Git Bash removed the backslashes. Put the path in quotes with forward slashes: `"C:/Users/you/Downloads/key.json"` |
| `oda: command not found` right after installing | `uv tool update-shell`, then a new terminal |
| `gh is not logged in` | `gh auth login` |
| `this folder is not a git repo` | Run init inside the cloned repo folder |
| The hidden folder prompt does not accept typing (some Windows terminals) | Use PowerShell, or set `ODA_FOLDER_ID` to the link before running init |
| The dry run fails at staging with "Google Drive API has not been used" or "access not configured" | Step 3 of the Google Cloud part was skipped: enable the Drive API, then rerun |
| The dry run stages 0 files, or fails at "not found" | The folder is not shared with the service account's email, or `DATA_FOLDER_ID` is another folder |
| `HTTP 404 ... oda-run.yml` just after the first push | GitHub is still registering the workflow. Wait a minute; `oda run --dry-run` |
| `git has no name and email here` | Fine: init commits as their GitHub account and changes no settings |
| The dry run fails at `expect_files` | The data patterns match more or fewer files than expected; fix `data.include` or the range |

### Bringing in code from an existing private repo

After init (init refuses a repo that already has files), for each library repo they own:
`oda library add you/yourlib` (a read-only deploy key), then `uv add "git+https://github.com/you/yourlib"`,
then `private_libraries: ["you/yourlib"]` under `run:` in `oda.yml`, then commit and push. The
project uses the library **at the exact commit in `uv.lock`**: not a copy, and not live. To take a
newer version, `uv lock --upgrade-package yourlib`, commit, push. The library must be an installable
Python package (a `pyproject.toml`).

For a repo that is **not** a package (loose scripts, a folder of modules): `oda code add you/scripts`
(a read-only deploy key), then `code_repos: ["you/scripts"]` under `run:` in `oda.yml` and commit
(`authoring.md`, `run.code_repos`). Nothing is installed: its files appear at `{code}/scripts/` in each
run, at its latest commit (recorded), or pin one with `you/scripts@<commit>`. This is also the way to
use a repo whose code should stay up to date without editing the project. Neither a claude.ai chat
nor the browser route can make the deploy key; Claude Code or a terminal can.

## After setup, on any route: a Claude Project for the repo

Offer this at the end of setup. In claude.ai: **Projects**, **New project** named after the repo,
with these instructions (fill in the repo):

> This project's O.D.A. repository is `<owner>/<repo>`. Use the oda skill. Before answering, read
> earlier analyses and run records from that repository with the GitHub connector, and save every
> analysis and figure there.

Every chat started in that Project then knows where the analyses, results and run records are,
which is what lets work continue across chats. Adding the repo to the Project's files is optional
and a snapshot (it does not see later runs until refreshed); the GitHub connector reads it live.
You cannot create the Project yourself: give them the text to paste.

## Route 2: only a browser (works on a phone)

For people without Claude Code. You cannot click for them; give them the steps one at a time.

1. On the ODA template repository, **Use this template** > **Create a new repository**, choose
   **Private**.
2. **Settings** > **Secrets and variables** > **Actions** > **New repository secret**: add
   `DATA_SA_KEY` (open the key file in a text editor, paste all of it) and `DATA_FOLDER_ID` (the
   folder's link, or the part after `/folders/`). More folders: `DATA_FOLDER_ID_2`,
   `DATA_FOLDER_ID_3`, ... up to `_8`, each shared with the service account as Viewer.
3. **Actions** tab > **ODA** > **Run workflow** with **dry run** ticked; its summary gives the
   file count. Nothing in `oda.yml` needs editing first: the template already reads every file in
   the folders.
4. **Run workflow** again without dry run: the example analysis commits a figure and a
   `run_record.json` under `results/quick/...`. Setup is done.

Web-only repos keep `lock: auto` (ODA updates `uv.lock` for them). They cannot use `oda.yml`'s
`schedule` field, which `oda init` writes into the workflow file on a computer, but a chat can add
a schedule file for them (`scripts/make_schedule.py`, see bridge.md). Private libraries need route 1.
