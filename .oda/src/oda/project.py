"""Setting a project up: `oda init`, `oda lock`, `oda library add`.

Secrets come from a file or a hidden prompt and go to `gh secret set` on standard input.
None is ever an argument, printed, or written anywhere but GitHub.
"""
from __future__ import annotations

import getpass
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from . import tools, vendor
from .tools import ToolError
from .validate import validate_file

SLOTS = [f"LIB_KEY_{i}" for i in range(1, 5)]


def say(msg=""):
    print(msg, flush=True)


# ---- the Drive key and folder ----

def read_key(path) -> str:
    """The service-account key file as one line of JSON. GitHub masks a multi-line secret
    line by line in logs, so it is stored on one line."""
    p = Path(path).expanduser()
    if not p.is_file():
        if re.match(r"^[A-Za-z]:[^\\/]", str(path)):
            # Git Bash removes unquoted backslashes: C:\Users\you\key.json arrives as C:Usersyoukey.json.
            raise ToolError(f"--key: there is no file at {path}. The backslashes in the path seem to have been "
                            "removed by your terminal (Git Bash does this). Expected: the path in quotes, or with "
                            "forward slashes. Example: oda init --key \"C:/Users/you/Downloads/my-key.json\"")
        raise ToolError(f"--key: there is no file at {p}. Expected: the JSON key file you downloaded for your "
                        "service account. Example: oda init --key ~/Downloads/my-project-1a2b3c.json")
    try:
        k = json.loads(p.read_text(encoding="utf-8-sig"))
    except ValueError:
        raise ToolError(f"--key: {p.name} is not a JSON file. Expected: the key file Google Cloud gave you "
                        "(Keys > Add key > JSON). Example: oda init --key my-project-1a2b3c.json") from None
    return _check_key(k, p.name)


def _check_key(k, where: str) -> str:
    if not isinstance(k, dict) or k.get("type") != "service_account" or "private_key" not in k or "client_email" not in k:
        raise ToolError(f"--key: {where} is JSON but not a service-account key. Expected: a file with "
                        "\"type\": \"service_account\", a private_key and a client_email. Example: make one at "
                        "IAM & Admin > Service accounts > your account > Keys > Add key > JSON.")
    return json.dumps(k, separators=(",", ":"))


def cannot_hide_input() -> bool:
    """True in a Windows terminal that is not a console (Git Bash), where getpass would hang or echo.
    A function of its own so tests can say which terminal they mean without changing os.name, which
    would break pathlib for the rest of the test."""
    return os.name == "nt" and not sys.stdin.isatty()


def ask_key() -> str:
    """The key's contents, pasted at a hidden prompt in the person's own terminal. Read line
    by line until it is complete JSON; never echoed, printed or written to a file."""
    if cannot_hide_input():
        raise ToolError("--paste-key: this terminal cannot hide what you paste (Git Bash on Windows), so the key "
                        "would show on screen. Expected: PowerShell, or the key file's location. Example: in "
                        "PowerShell, oda init --paste-key; or oda init --key \"C:/Users/you/Downloads/key.json\"")
    say("Paste the whole key file now (open it in a text editor, select all, copy). Nothing shows as you paste.")
    lines = []
    for _ in range(400):
        lines.append(getpass.getpass(""))
        text = "\n".join(lines).strip()
        if not text:
            continue
        try:
            k = json.loads(text)
        except ValueError:
            if text.startswith("{"):
                continue
            k = None
        say("  read the pasted key")
        return _check_key(k, "the pasted text")
    raise ToolError("--paste-key: the pasted text never became a complete key file. Expected: the whole file, "
                    "from its first { to its last }. Example: open the .json file, select all, copy, paste")


def folder_id(text: str) -> str:
    """A Drive folder ID, from the ID itself or the folder's web address."""
    text = text.strip()
    m = re.search(r"/folders/([A-Za-z0-9_-]{10,})", text) or re.fullmatch(r"([A-Za-z0-9_-]{10,})", text)
    if not m:
        raise ToolError("the Drive folder was not recognised. Expected: the folder's ID, or its web address "
                        "containing /folders/<ID>. Example: https://drive.google.com/drive/folders/1AbC...xyz")
    return m.group(1)


FOLDER_SLOTS = ["DATA_FOLDER_ID"] + [f"DATA_FOLDER_ID_{i}" for i in range(2, 9)]   # as folders.SLOTS


def folder_ids(values) -> list:
    """Folder IDs from IDs or links, each value possibly holding several (lines, spaces, commas)."""
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    out = []
    for v in values:
        for token in (t for t in re.split(r"[\s,]+", v or "") if t):
            fid = folder_id(token)
            if fid not in out:
                out.append(fid)
    return out


def ask_folders() -> list:
    """Ask for Drive folders, one at a time, until Enter. Hidden where the terminal can hide it."""
    if os.environ.get("ODA_FOLDER_ID"):
        return folder_ids(os.environ["ODA_FOLDER_ID"])
    out = []
    while len(out) < len(FOLDER_SLOTS):
        prompt = ("Drive folder link or ID (Enter to skip): " if not out
                  else "Another folder to read, link or ID (Enter when done): ")
        if cannot_hide_input():
            # Git Bash's terminal is not a Windows console, where getpass would hang. A folder ID
            # is useless without the key, so ask openly here; PowerShell gets the hidden prompt.
            if not out:
                say("(This terminal cannot hide what you type. The folder ID alone gives no access.)")
            try:
                v = input(prompt)
            except EOFError:
                break
        else:
            try:
                v = getpass.getpass(prompt.replace(" (", " (hidden; "))
            except EOFError:      # nobody at the keyboard (Claude Code's shell): ODA_FOLDER_ID gives them
                say("")
                break
        if not v.strip():
            break
        out += [f for f in folder_ids(v) if f not in out]
    return out


# ---- other storage, through an rclone remote ----

def rclone_config_show(name: str) -> str | None:
    """The section of the user's own rclone config for one remote, or None if there is no such
    remote. Run on the user's computer; the text goes only to `gh secret set`."""
    exe = shutil.which("rclone")
    if not exe:
        raise ToolError("--remote needs rclone on this computer, where you made the remote. Expected: rclone "
                        "installed and a remote made with rclone config. Example: winget install Rclone.Rclone "
                        "(Windows) or brew install rclone (macOS), then rclone config")
    import subprocess
    r = subprocess.run([exe, "config", "show", name], capture_output=True, text=True)
    text = r.stdout if r.returncode == 0 else ""
    return text if re.search(r"^\s*type\s*=", text, re.M) else None


def folder_paths(values) -> list:
    """Folder paths inside a remote, as given (one per value or line; spaces are kept)."""
    from .folders import FolderError, folder_paths as paths
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    try:
        return paths({FOLDER_SLOTS[0]: "\n".join(values)})
    except FolderError:
        raise ToolError("a folder path holds '..'. Expected: a path inside your storage, with forward slashes, "
                        "or / for all of it. Example: Lab data/FSCV") from None


def ask_paths() -> list:
    """Ask for folder paths in the remote, one at a time, until Enter."""
    if os.environ.get("ODA_FOLDER_ID"):
        return folder_paths(os.environ["ODA_FOLDER_ID"].splitlines())
    out = []
    while len(out) < len(FOLDER_SLOTS):
        try:
            v = input("Folder in that storage to read, e.g. Lab data/FSCV, or / for all of it (Enter to skip): "
                      if not out else "Another folder to read (Enter when done): ")
        except EOFError:          # nobody at the keyboard (Claude Code's shell): ODA_FOLDER_ID gives them
            say("")
            break
        if not v.strip():
            break
        out += [p for p in folder_paths(v) if p not in out]
    return out


def ask_folder() -> str | None:
    """The first folder only (kept for callers of the one-folder version)."""
    ids = ask_folders()
    return ids[0] if ids else None


# ---- oda init ----

def commit_identity(repo_dir: Path) -> list:
    """git -c options for init's one commit. Your own git name and email when set; on a fresh
    machine, your GitHub account with GitHub's private noreply address. Nothing is
    configured either way."""
    # Only an identity you set counts. macOS git otherwise guesses one from the machine
    # (name <user@host.local>), which GitHub cannot link to your account (CI, macOS).
    def chosen(key, envs):
        return any(os.environ.get(e) for e in envs) or \
            tools.git("config", "--get", key, cwd=repo_dir, check=False).stdout.strip() != ""
    if chosen("user.name", ("GIT_AUTHOR_NAME",)) and chosen("user.email", ("GIT_AUTHOR_EMAIL", "EMAIL")):
        return []
    me = tools.gh_json("api", "user") or {}
    login, uid = me.get("login"), me.get("id")
    if not login or not uid:
        raise ToolError("git has no name and email set, and your GitHub account could not be read. Expected: a git "
                        "identity. Example: git config --global user.name \"Your Name\" and "
                        "git config --global user.email you@example.com")
    email = f"{uid}+{login}@users.noreply.github.com"
    say(f"  git has no name and email here, so init's commit is made as {login} <{email}> "
        "(GitHub's private address for you). Nothing in your git settings is changed.")
    return ["-c", f"user.name={login}", "-c", f"user.email={email}"]


def init(*, key=None, folder=None, ask=True, push=True, dry_run=True, cwd=None, paste_key=False,
         remote=None) -> dict:
    """Put ODA into the repo in cwd. Returns what was done, for tests and for the summary."""
    cwd = Path(cwd or Path.cwd())
    top = tools.git("rev-parse", "--show-toplevel", cwd=cwd, check=False)
    if top.returncode != 0:
        raise ToolError("this folder is not a git repo. Expected: a clone of your project's GitHub repo. "
                        "Example: gh repo clone you/yourproject, cd yourproject, oda init")
    repo_dir = Path(top.stdout.strip())
    tools.need_login()
    repo = tools.repo_name(cwd=repo_dir)
    say(f"Setting up ODA in {repo} ({repo_dir})")
    done = {"repo": repo, "generated": [], "starter": [], "secrets": [], "locked": False, "pushed": False, "run": None}

    # Check every input before writing anything, so a mistake leaves the repo as it was.
    theirs = existing_files(repo_dir)
    if theirs:
        shown = ", ".join(theirs[:3]) + (f" and {len(theirs) - 3} more" if len(theirs) > 3 else "")
        raise ToolError(f"{repo} already holds files ({shown}), and ODA sets up only in a new, empty repository, "
                        "so that its example and lock never mix with your files. Expected: a new private repo "
                        "with nothing in it, or only a README, LICENSE or .gitignore. Example: gh repo create "
                        "myproject --private --clone, cd myproject, oda init. To use this repo's code in that project, "
                        f"run there: oda library add {repo}")
    if remote and (key or paste_key):
        raise ToolError("--remote and --key were both given. Expected: --key for Google Drive, or --remote for "
                        "another storage service, not both. Example: oda init --remote labonedrive")
    conf = None
    if remote:
        conf = rclone_config_show(remote)
        if conf is None:
            raise ToolError(f"rclone has no remote called {remote} on this computer. Expected: the name of a remote "
                            "you made with rclone config (rclone listremotes shows them, without the colon). "
                            "Example: oda init --remote labonedrive")
    key_json = read_key(key) if key else (ask_key() if paste_key else None)
    ident = commit_identity(repo_dir)
    if remote:
        ids = folder_paths(folder) if folder is not None else (ask_paths() if ask else [])
    else:
        ids = folder_ids(folder) if folder is not None else (ask_folders() if ask else [])
    if len(ids) > len(FOLDER_SLOTS):
        raise ToolError(f"{len(ids)} folders were given; a project reads at most eight "
                        f"({FOLDER_SLOTS[0]} to {FOLDER_SLOTS[-1]}). Expected: eight folders or fewer. "
                        "Example: put related folders inside one folder and share that one")
    folder = ids[0] if ids else None
    source = "rclone" if remote else ("drive" if folder else None)
    had_yml = (repo_dir / "oda.yml").exists()
    if not had_yml:
        done["starter"] = vendor.write_starter(repo_dir, drive=source or False)
        say(f"  no oda.yml yet, so wrote the toy project to start from: {', '.join(done['starter'])}")
    else:
        # A starter an earlier init wrote but never committed (it stopped partway) is still ODA's
        # to commit. Files you have committed and then edited are yours, and are left alone.
        untracked = set(tools.git("ls-files", "--others", "--exclude-standard", cwd=repo_dir).stdout.split())
        # Staged but never committed counts too: an init can stage everything, then fail to commit.
        untracked |= set(tools.git("diff", "--cached", "--name-only", "--diff-filter=A", cwd=repo_dir).stdout.split())
        done["starter"] = [f for f in vendor.STARTER + [".github/dependabot.yml"] if f in untracked]
    r = validate_file(repo_dir / "oda.yml")
    for p in r.problems:
        say(p.render("oda.yml"))
    if not r.ok:
        raise ToolError("oda.yml has the problems above. Fix them, then run oda init again.")
    done["generated"] = vendor.write(repo_dir, schedule=r.config.get("schedule"))
    say(f"  wrote ODA's workflows and code ({len(done['generated'])} files, generated: do not edit)"
        + (f"; runs {r.config['schedule']} on a schedule" if r.config.get("schedule") else ""))

    install = r.config["run"].get("install") or ("uv.lock" if (repo_dir / "pyproject.toml").is_file() else None)
    if install and install.endswith("uv.lock") and (repo_dir / os.path.dirname(install) / "pyproject.toml").is_file():
        done["locked"] = lock(cwd=repo_dir / os.path.dirname(install), quiet=True)

    if key_json:
        tools.set_secret(repo, "DATA_SA_KEY", key_json)
        done["secrets"].append("DATA_SA_KEY")
    if conf:
        tools.set_secret(repo, "DATA_RCLONE_CONF", conf)
        done["secrets"].append("DATA_RCLONE_CONF")
        from .folders import remote_warnings
        for w in remote_warnings(conf):
            say(f"  note: {w}")
    for slot, fid in zip(FOLDER_SLOTS, ids):
        tools.set_secret(repo, slot, fid)
        done["secrets"].append(slot)
    if ids:
        stale = [s for s in FOLDER_SLOTS[len(ids):] if s in tools.secret_names(repo)]
        if stale:
            say(f"  note: {', '.join(stale)} {'is' if len(stale) == 1 else 'are'} still set from before, so "
                f"{'that folder is' if len(stale) == 1 else 'those folders are'} still read. Delete "
                f"{'it' if len(stale) == 1 else 'them'} under Settings > Secrets and variables > Actions "
                "if that is not what you want.")
    if done["secrets"]:
        say(f"  stored {', '.join(done['secrets'])} as repository secrets")
    if key:
        say(f"  You can delete {Path(key).name} now: GitHub holds the key, and you can make a fresh one any time.")
    if r.config["data"]["source"] == "drive" and not {"DATA_SA_KEY", "DATA_FOLDER_ID"} <= (set(done["secrets"]) | tools.secret_names(repo)):
        say("  warning: data.source is drive, but DATA_SA_KEY or DATA_FOLDER_ID is not set yet; "
            "run oda init --key <key file> to set them.")
    if r.config["data"]["source"] == "rclone" and not {"DATA_RCLONE_CONF", "DATA_FOLDER_ID"} <= (set(done["secrets"]) | tools.secret_names(repo)):
        say("  warning: data.source is rclone, but DATA_RCLONE_CONF or DATA_FOLDER_ID is not set yet; "
            "run oda init --remote <remote name> to set them.")

    files = done["generated"] + done["starter"] + (["uv.lock"] if done["locked"] else [])
    tools.git("add", "--", *files, cwd=repo_dir)
    if tools.git("diff", "--cached", "--quiet", cwd=repo_dir, check=False).returncode != 0:
        tools.git(*ident, "commit", "-q", "-m", "oda init: ODA's workflows and code" + (", and a starter project" if done["starter"] else ""),
                  cwd=repo_dir)
        say("  committed")
    if not push:
        say("Not pushed (--no-push). Push, then start a dry run with:  oda run --dry-run")
        return done
    branch = tools.git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo_dir).stdout.strip()
    tools.git("push", "-q", "origin", f"HEAD:{branch}", cwd=repo_dir)
    done["pushed"] = True
    say(f"  pushed to {branch}")
    if dry_run:
        from . import remote
        say("Starting a dry run, which stages your data and runs nothing:")
        done["run"] = remote.dispatch(repo, dry_run=True, ref=branch)
    return done


# What a new repository can hold and still be new: what GitHub's new-repository page adds.
NEW_REPO_FILES = ("readme", "license", "licence", ".gitignore", ".gitattributes")


def existing_files(repo_dir: Path) -> list:
    """Files that make this an existing project rather than a new repo: anything tracked
    or untracked (not ignored) beyond NEW_REPO_FILES, unless it is already an ODA repo (oda.yml)."""
    if (repo_dir / "oda.yml").exists():
        return []
    out = tools.git("ls-files", "--cached", "--others", "--exclude-standard", cwd=repo_dir).stdout.splitlines()
    return sorted({f for f in out if f and ("/" in f or not f.lower().startswith(NEW_REPO_FILES))})


# ---- oda lock ----

def lock(cwd=None, quiet=False) -> bool:
    """Make uv.lock current with pyproject.toml. True if it changed."""
    cwd = Path(cwd or Path.cwd())
    if not (cwd / "pyproject.toml").is_file():
        raise ToolError("there is no pyproject.toml here. Expected: your project's pyproject.toml, listing its "
                        "packages. Example: run oda lock in the folder that holds oda.yml.")
    before = (cwd / "uv.lock").read_bytes() if (cwd / "uv.lock").is_file() else None
    tools.run([tools.find_uv(), "lock", "--project", str(cwd)])
    changed = (cwd / "uv.lock").read_bytes() != before
    if not quiet:
        say("uv.lock updated: commit it, and the next run is locked." if changed else "uv.lock was already up to date.")
    return changed


# ---- oda library add ----

def library_add(lib: str, cwd=None, code: bool = False) -> dict:
    """A read-only deploy key for one of your private libraries, or with
    code=True for a repo of code that is not a package (run.code_repos)."""
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", lib):
        raise ToolError(f"{lib!r} is not a repo name. Expected: owner/repo, with no https:// and no .git. "
                        "Example: oda library add you/yourlib")
    tools.need_login()
    project = tools.repo_name(cwd=cwd)
    owner = project.split("/")[0]
    if lib.split("/")[0].lower() != owner.lower():
        raise ToolError(f"{lib} is not owned by {owner}, the owner of {project}. ODA uses only your own private "
                        f"libraries, from repos of the same account. Expected: a repo under {owner}/. "
                        f"Example: oda library add {owner}/yourlib")
    tools.gh("repo", "view", lib, "--json", "nameWithOwner")
    used = tools.secret_names(project)
    free = [s for s in SLOTS if s not in used]
    if not free:
        raise ToolError(f"{project} already has deploy keys in all four slots, {SLOTS[0]} to {SLOTS[-1]}. "
                        "Expected: at most four private libraries per project in this version. "
                        "Example: delete an unused LIB_KEY_ secret under Settings > Secrets and variables > Actions.")
    slot = free[0]
    tmp = Path(tempfile.mkdtemp(prefix="oda-key-"))
    try:
        k = tmp / "key"
        tools.run([tools.find_keygen(), "-q", "-t", "ed25519", "-N", "", "-C", f"oda {project} {slot}", "-f", str(k)])
        # Read-only: no --allow-write.
        tools.gh("repo", "deploy-key", "add", str(k.with_suffix(".pub")), "--repo", lib, "--title", f"oda: {project} ({slot})")
        tools.set_secret(project, slot, k.read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    say(f"Added a read-only deploy key to {lib} and stored its private half in {project} as {slot}.")
    if code:
        say("Next, if you have not yet: in oda.yml, under run:")
        say(f"  code_repos: [\"{lib}\"]     (its latest commit each run; or \"{lib}@<full commit>\" for one version)")
        say(f"Then commit oda.yml. In the command, its files are at {{code}}/{lib.split('/')[1]}/, and its top-level")
        say("Python files can be imported directly.")
        return {"library": lib, "slot": slot, "code": True}
    say("Next, if you have not yet:")
    say(f"  1. uv add \"git+https://github.com/{lib}\"     (adds it to pyproject.toml and uv.lock)")
    say(f"  2. in oda.yml, under run:   private_libraries: [\"{lib}\"]")
    say("  3. commit pyproject.toml, uv.lock and oda.yml")
    return {"library": lib, "slot": slot}
