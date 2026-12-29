"""Several Drive folders per project: which folders, what they are called, and the fetch.

What a project can ever read is the folders named in its secrets, `DATA_FOLDER_ID` and
`DATA_FOLDER_ID_2` to `DATA_FOLDER_ID_8`, and shared with its service account: never anything
else in Drive, whatever `oda.yml` says. With one folder, its files are at the top of `{data}`,
as they always were. With several, each folder's files are under `{data}/<folder name>/`, and
`data.include`/`exclude` see the folder name first.

Runs in stage, the only job that holds the key. Folder IDs are treated as secret: they are
masked in the log and never printed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .select import rclone_prune_rules, select

SLOTS = ["DATA_FOLDER_ID"] + [f"DATA_FOLDER_ID_{i}" for i in range(2, 9)]
_ID = r"[A-Za-z0-9_-]{10,}"
_UNSAFE = re.compile(r'[/\\:*?"<>|\x00-\x1f]+')


class FolderError(Exception):
    pass


def folder_ids(env) -> list:
    """The folder IDs in the secrets, in slot order, each once. A secret may hold an ID, a link,
    or several of either separated by lines, spaces or commas."""
    out = []
    for slot in SLOTS:
        raw = (env.get(slot) or "").strip()
        for token in (t for t in re.split(r"[\s,]+", raw) if t):
            m = re.search(rf"/folders/({_ID})", token) or re.fullmatch(f"({_ID})", token)
            if not m:
                raise FolderError(
                    f"The secret {slot} holds something that is not a Drive folder ID or a folder link. "
                    "Expected: the part of the folder's address after /folders/, or the whole address; "
                    "several folders go in DATA_FOLDER_ID_2, DATA_FOLDER_ID_3 and so on. "
                    "Example: https://drive.google.com/drive/folders/1AbC...xyz")
            if m.group(1) not in out:
                out.append(m.group(1))
    return out


def folder_paths(env) -> list:
    """For source: rclone: folder paths inside the remote, in slot order, each once. One per
    secret, or one per line; spaces are part of a path; `/` alone means the whole remote."""
    out = []
    for slot in SLOTS:
        for line in (l.strip() for l in (env.get(slot) or "").splitlines()):
            if not line:
                continue
            path = line.strip("/")
            if ".." in path.split("/"):
                raise FolderError(f"The secret {slot} holds a folder path with '..', which could leave the folder "
                                  "it names. Expected: a path inside your storage, with forward slashes. "
                                  "Example: Lab data/FSCV")
            if path not in out:
                out.append(path)
    return out


def remote_env(conf: str) -> dict:
    """DATA_RCLONE_CONF (one rclone config section, as `rclone config show <name>` prints it) as
    rclone's environment for a remote named `oda`, so it is never written to a file."""
    env = {}
    for raw in (conf or "").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";", "[")):
            continue
        key, sep, value = line.partition("=")
        if not sep or not key.strip():
            continue
        env["RCLONE_CONFIG_ODA_" + re.sub(r"[^A-Za-z0-9]", "_", key.strip()).upper()] = value.strip()
    if not env.get("RCLONE_CONFIG_ODA_TYPE"):
        raise FolderError("The secret DATA_RCLONE_CONF is not an rclone remote's configuration (it has no type). "
                          "Expected: the whole section that rclone config show <name> prints on your computer. "
                          "Example: [labdrive], then type = onedrive, then its other lines")
    return env


def remote_warnings(conf: str) -> list:
    """What to tell the person about a remote whose login may not last on GitHub, where rclone
    cannot save a renewed login back into the secret. Never echoes a value."""
    keys = {}
    for raw in (conf or "").splitlines():
        k, sep, v = raw.strip().partition("=")
        if sep:
            keys[k.strip().lower()] = v.strip()
    kind = keys.get("type", "")
    if kind == "box" and keys.get("client_credentials", "").lower() != "true":
        if keys.get("box_config_file"):
            return ["Box: this remote reads its login from a file on your computer (box_config_file), which "
                    "GitHub's computers do not have, so it will fail there. Use a Box app approved by your Box "
                    "administrator with client_credentials = true instead, or copy the data to Google Drive."]
        return ["Box renews its login on every use and each renewal can be used only once, but GitHub "
                "cannot save the renewed login back into the secret, so this remote will likely stop working "
                "after its first run. A Box app approved by your Box administrator, with client_credentials "
                "= true, avoids this; otherwise copy the data to Google Drive."]
    if kind == "iclouddrive":
        return ["iCloud Drive: this secret holds your Apple ID password (in rclone's reversible form), and "
                "Apple ends the sign-in after 30 days, so runs will fail each month until you sign in again "
                "(rclone config reconnect, then oda init --remote again). A folder synced by Google Drive for "
                "desktop is the steadier route."]
    if kind == "onedrive":
        return ["OneDrive: GitHub cannot save OneDrive's renewed login back into the secret, so the stored "
                "login will likely stop working about 90 days after this setup, used or not (not yet measured). "
                "Then sign in again on this computer (rclone config reconnect <remote>:) and run oda init "
                "--remote again."]
    return []


def names(ids, shared_listing) -> tuple:
    """A distinct, path-safe name for each folder, from the service account's shared-with-me
    listing; `folder-<n>` (with a warning) when a folder is not in it."""
    by_id = {i.get("ID"): i.get("Name") for i in shared_listing if i.get("IsDir") and i.get("ID")}
    out, warnings = [], []
    for n, fid in enumerate(ids, 1):
        name = _UNSAFE.sub("-", (by_id.get(fid) or "").strip()).strip(" .-")
        if not name:
            name = f"folder-{n}"
            warnings.append(f"the name of folder {n} (from {SLOTS[n - 1] if n <= len(SLOTS) else 'a folder secret'}) "
                            f"could not be read, so its files are under {name}/. Sharing that folder itself "
                            "with the service account, rather than a folder above it, lets ODA see its name")
        base, k = name, 2
        while name.lower() in (o.lower() for o in out):
            name, k = f"{base} ({k})", k + 1
        out.append(name)
    return out, warnings


def _prune_for(exclude, name):
    """rclone prune rules for one folder. With several folders, an exclude applies to a folder
    only when it starts with that folder's name."""
    if not name:
        return rclone_prune_rules(exclude)
    mine = [p[len(name) + 1:] for p in exclude if p.startswith(name + "/")]
    return rclone_prune_rules(mine)


def _where(source, fid):
    """rclone's arguments naming one folder: a Drive folder by ID, or a path in the `oda` remote."""
    return [":drive:", "--drive-root-folder-id", fid] if source == "drive" else [f"oda:{fid}"]


def check_fetch(pats, chosen, everything, sizes):
    """A fetch run must match something, and stay under the caps, before anything is copied."""
    from .plan import FETCH_EXAMPLE, FETCH_MAX_FILES, FETCH_MAX_MB
    if not chosen:
        tops = sorted({p.split("/")[0] + ("/" if "/" in p else "") for p in everything})
        seen = ", ".join(tops[:8]) + (", ..." if len(tops) > 8 else "")
        raise FolderError(f"No file in your data folder matches {' '.join(pats)} ({len(everything)} file(s) listed; "
                          f"its top level has: {seen or 'nothing'}). Expected: patterns relative to the data folder, "
                          f"where * stays within one folder and ** crosses folders. Example: {FETCH_EXAMPLE}")
    total = sum(sizes.get(p, 0) for p in chosen)
    if len(chosen) > FETCH_MAX_FILES or total > FETCH_MAX_MB * 1_000_000:
        raise FolderError(f"{' '.join(pats)} matches {len(chosen)} file(s), {total / 1e6:,.0f} MB; a fetch takes at most "
                          f"{FETCH_MAX_FILES} files and {FETCH_MAX_MB} MB, so nothing was copied. Expected: narrower "
                          f"patterns, or an analysis run that reads the files where they are staged. Example: {FETCH_EXAMPLE}")


def fetch(plan: dict, dest: Path, work: Path, ids, rclone, log=print, source="drive") -> dict:
    """Stage the selected files of every folder into dest. rclone(args) runs rclone and returns
    its standard output. ids are Drive folder IDs, or with source "rclone" paths in the remote.
    Returns what was fetched, for the log and the tests."""
    dest, work = Path(dest), Path(work)
    work.mkdir(parents=True, exist_ok=True)
    d = plan["config"]["data"]
    if len(ids) == 1:
        labels = [""]
    elif source == "drive":
        shared = json.loads(rclone(["lsjson", ":drive:", "--drive-shared-with-me", "--dirs-only"]) or "[]")
        labels, warnings = names(ids, shared)
        for w in warnings:
            log(f"::warning title=ODA::{w}")
    else:
        keys = [f"path-{n}" for n in range(len(ids))]   # a path may be "" (the whole remote)
        listing = [{"ID": k, "Name": p.split("/")[-1] if p else "root", "IsDir": True} for k, p in zip(keys, ids)]
        labels, _ = names(keys, listing)
    listed, per_folder, sizes = 0, [], {}
    for n, (fid, label) in enumerate(zip(ids, labels), 1):
        rules = work / f"prune-{n}.txt"
        rules.write_text("".join(r + "\n" for r in _prune_for(d["exclude"], label)) + "+ **\n", encoding="utf-8")
        items = json.loads(rclone(["lsjson", *_where(source, fid), "-R", "--files-only",
                                   "--checkers", "16", "--filter-from", str(rules)]) or "[]")
        paths = [i["Path"] for i in items if not i.get("IsDir")]
        listed += len(paths)
        prefix = label + "/" if label else ""
        per_folder.append((fid, label, paths, prefix))
        sizes.update({prefix + i["Path"]: i.get("Size") or 0 for i in items if not i.get("IsDir")})
    everything = [prefix + p for _, _, paths, prefix in per_folder for p in paths]
    chosen = set(select(everything, d["include"], d["exclude"]))
    if plan.get("fetch"):
        check_fetch(plan["fetch"], chosen, everything, sizes)
    total = 0
    for n, (fid, label, paths, prefix) in enumerate(per_folder, 1):
        mine = sorted(p for p in paths if prefix + p in chosen)
        total += len(mine)
        if not mine:
            continue
        lst = work / f"files-{n}.txt"
        lst.write_text("".join(p + "\n" for p in mine), encoding="utf-8")
        target = dest / label if label else dest
        target.mkdir(parents=True, exist_ok=True)
        if source == "drive":
            rclone(["copy", ":drive:", str(target), "--drive-root-folder-id", fid, "--files-from-raw", str(lst),
                    "--no-traverse", "--transfers", "8", "--checkers", "16", "--drive-acknowledge-abuse"])
        else:
            rclone(["copy", f"oda:{fid}", str(target), "--files-from-raw", str(lst),
                    "--no-traverse", "--transfers", "8", "--checkers", "16"])
    where = "" if len(ids) == 1 else " across " + ", ".join(f"{l}/" for l in labels)
    log(f"listed {listed} file(s) on {'Drive' if source == 'drive' else 'your storage'}{where}; "
        f"{total} match data.include and data.exclude")
    return {"folders": labels, "listed": listed, "chosen": total}
