"""Validate oda.yml, and say what is wrong in words a non-programmer can act on.

One validator for every place that reads oda.yml: the `oda` client, and ODA's workflows,
which run `python -m oda validate --format github`. The JSON Schema in schema/oda.v1.json
is the source of truth; this module turns its errors into messages that name the field
and line, say what was expected, and give an example, and adds the
checks a schema cannot express.
"""
from __future__ import annotations

import copy
import difflib
import json
import re
from dataclasses import dataclass, field as dfield
from importlib import resources
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

SCHEMAS = {"oda": "oda.v1.json", "run_record": "run_record.v1.json"}
PLACEHOLDERS = ("data", "out", "config", "code")
CRON_FIELD = re.compile(r"^(\*|\d+)(-\d+)?(/\d+)?(,(\*|\d+)(-\d+)?(/\d+)?)*$")
RESERVED_FOLDERS = {".github": "its workflows", ".oda": "its own code", "results": "run results",
                    "analyses": "scripts saved from a chat"}


def load_schema(name: str) -> dict:
    """A schema by short name ("oda" or "run_record"), from the package, or from the repo's
    schema/ folder when running from a source checkout."""
    fname = SCHEMAS[name]
    try:
        return json.loads(resources.files("oda").joinpath("schema", fname).read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError):
        here = Path(__file__).resolve()
        for parent in here.parents:
            cand = parent / "schema" / fname
            if cand.is_file():
                return json.loads(cand.read_text(encoding="utf-8"))
        raise


@dataclass
class Problem:
    severity: str          # "error" stops a run; "warning" does not
    field: str             # dotted path, e.g. "run.python" or "outputs.commit[0]"
    line: int | None
    message: str           # what is wrong, in plain words
    expected: str          # what a right value looks like
    example: str           # a line (or a few) of YAML

    def render(self, filename: str = "oda.yml") -> str:
        where = f"{filename}, line {self.line}" if self.line else filename
        head = f"{self.severity.upper()}: {where}" + (f", {self.field}" if self.field else "")
        ex = "\n".join("    " + l for l in self.example.splitlines())
        return f"{head}\n  {self.message}\n  Expected: {self.expected}\n  Example:\n{ex}"


@dataclass
class Result:
    problems: list[Problem] = dfield(default_factory=list)
    config: dict | None = None          # with defaults filled in, when there are no errors
    default_profile: str | None = None

    @property
    def ok(self) -> bool:
        return not any(p.severity == "error" for p in self.problems)


# ---------------------------------------------------------------------------------------

def _fmt_path(path) -> str:
    out = ""
    for p in path:
        out += f"[{p}]" if isinstance(p, int) else (f".{p}" if out else str(p))
    return out


def _sub(schema: dict, path) -> dict | None:
    node = schema
    for p in path:
        if node is None:
            return None
        if isinstance(p, int):
            node = node.get("items")
        elif p in node.get("properties", {}):
            node = node["properties"][p]
        elif isinstance(node.get("additionalProperties"), dict):
            node = node["additionalProperties"]
        else:
            return None
    return node


class _Walker:
    """Line numbers, raw scalar text, and duplicate keys, from YAML's node tree."""

    def __init__(self, root):
        self.lines: dict[tuple, int] = {}
        self.raw: dict[tuple, str] = {}
        self.dups: list[tuple[tuple, int]] = []
        if root is not None:
            self.lines[()] = root.start_mark.line + 1
            self._walk(root, ())

    def _walk(self, node, path):
        if isinstance(node, yaml.MappingNode):
            seen = set()
            for k, v in node.value:
                key = k.value
                here = path + (key,)
                if key in seen:
                    self.dups.append((here, k.start_mark.line + 1))
                seen.add(key)
                self.lines.setdefault(here, k.start_mark.line + 1)
                self._walk(v, here)
        elif isinstance(node, yaml.SequenceNode):
            for i, v in enumerate(node.value):
                here = path + (i,)
                self.lines[here] = v.start_mark.line + 1
                self._walk(v, here)
        elif isinstance(node, yaml.ScalarNode):
            self.raw[path] = node.value

    def line(self, path) -> int | None:
        path = tuple(path)
        while path not in self.lines and path:
            path = path[:-1]
        return self.lines.get(path)


def _guess_field(lines: list[str], i: int) -> str:
    """The dotted key path of line i (0-based), read from the indentation, for problems
    found before YAML can be parsed at all."""
    key = re.compile(r"^(\s*)(?:-\s+)?([A-Za-z0-9_.-]+)\s*:")
    m = key.match(lines[i])
    if not m:
        return "(whole file)"
    parts, indent = [m.group(2)], len(m.group(1))
    for j in range(i - 1, -1, -1):
        mj = key.match(lines[j])
        if mj and len(mj.group(1)) < indent:
            parts.insert(0, mj.group(2))
            indent = len(mj.group(1))
            if indent == 0:
                break
    return ".".join(parts)


def _err(field, line, message, sub, schema_fallback=None, severity="error"):
    s = sub or schema_fallback or {}
    return Problem(severity, field, line, message,
                   s.get("x-expected", "a value of the right kind"), s.get("x-example", "oda: 1"))


def _describe(value) -> str:
    if value is None:
        return "nothing"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return f"the number {value}"
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, list):
        return "a list"
    if isinstance(value, dict):
        return "a section of fields"
    return repr(value)


def _schema_problems(data, schema, w: _Walker) -> list[Problem]:
    out: list[Problem] = []
    seen: set[str] = set()
    typo_targets: set[tuple] = set()
    errors = sorted(Draft202012Validator(schema).iter_errors(data), key=lambda e: list(e.path))

    # Unknown fields first, so a typo does not also report the field it was meant to be.
    for e in errors:
        if e.validator != "additionalProperties" or not isinstance(e.instance, dict):
            continue
        allowed = list(e.schema.get("properties", {}))
        for name in [k for k in e.instance if k not in allowed]:
            path = list(e.path) + [name]
            guess = difflib.get_close_matches(str(name), allowed, n=1, cutoff=0.6)
            msg = f"`{name}` is not a field ODA knows here."
            if guess:
                msg += f" Did you mean `{_fmt_path(list(e.path) + [guess[0]])}`?"
                typo_targets.add(tuple(e.path) + (guess[0],))
            sub = e.schema["properties"][guess[0]] if guess else None
            p = Problem("error", _fmt_path(path), w.line(path), msg,
                        "one of: " + ", ".join(allowed),
                        (sub or {}).get("x-example") or e.schema.get("x-example", "oda: 1"))
            out.append(p)
            seen.add(p.field)

    for e in errors:
        if e.validator == "additionalProperties":
            continue
        path = list(e.path)
        sub = _sub(schema, path)
        if e.validator == "required":
            missing = re.search(r"'([^']+)' is a required property", e.message).group(1)
            if tuple(path) + (missing,) in typo_targets:
                continue
            path = path + [missing]
            sub = _sub(schema, path)
            if _fmt_path(path) == "data.include" and isinstance(e.instance, dict) and e.instance.get("source") == "repo":
                msg = ("With data.source: repo, `data.include` is required: it says which files in the repo are "
                       "the data, so ODA never stages the whole repo.")
            else:
                msg = f"`{_fmt_path(path)}` is missing, and ODA needs it."
        elif e.validator == "propertyNames":
            msg = f"`{e.instance}` can't be used as a name here."
        elif _fmt_path(path) == "run.python" and isinstance(e.instance, (int, float)) and not isinstance(e.instance, bool):
            raw = w.raw.get(tuple(path), str(e.instance))
            msg = (f"Found {e.instance}, a number. YAML reads an unquoted {raw} as the number "
                   f"{e.instance}, so put the version in quotes.")
        elif isinstance(e.instance, bool) and e.validator in ("type", "enum", "const", "pattern"):
            raw = w.raw.get(tuple(path), "")
            msg = (f"Found {_describe(e.instance)}{f' (you wrote {raw})' if raw else ''}. YAML reads "
                   "unquoted yes, no, on and off as true/false. If you meant the word, put it in quotes.")
        elif e.validator in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"):
            msg = f"Found {_describe(e.instance)}, which is out of range."
        elif e.validator in ("minItems", "maxItems"):
            msg = f"Found a list of {len(e.instance)} item(s)."
        elif e.validator == "uniqueItems":
            msg = "The same entry appears more than once."
        else:
            msg = f"Found {_describe(e.instance)}."
        p = _err(_fmt_path(path), w.line(path), msg, sub, schema)
        if p.field in seen:
            continue
        seen.add(p.field)
        out.append(p)
    return out


def _semantic_problems(c: dict, schema, w: _Walker) -> list[Problem]:
    out: list[Problem] = []
    S = lambda *p: _sub(schema, p)

    profiles = c.get("profiles") or {}
    # A profile may have its own command; each command is checked where it is written.
    commands = [("run.command", ("run", "command"), c.get("run", {}).get("command", ""))]
    for pname, pv in profiles.items():
        if isinstance(pv, dict) and isinstance(pv.get("command"), str):
            commands.append((f"profiles.{pname}.command", ("profiles", pname, "command"), pv["command"]))
    used_by = {}
    for field, path, cmd in commands:
        used = used_by.setdefault(field, set())
        for m in re.finditer(r"(?<!\$)\{([A-Za-z_]+)\}", cmd or ""):
            name = m.group(1)
            if name in PLACEHOLDERS:
                used.add(name)
                continue
            guess = difflib.get_close_matches(name, PLACEHOLDERS, n=1, cutoff=0.5)
            if guess:
                out.append(_err(field, w.line(path),
                                f"`{{{name}}}` is not a placeholder ODA fills in. Did you mean `{{{guess[0]}}}`? "
                                "ODA replaces {data}, {out}, {config} and {code}.", S("run", "command")))
            else:
                out.append(_err(field, w.line(path),
                                f"`{{{name}}}` is not one of ODA's placeholders, so it is passed to your command as written.",
                                S("run", "command"), severity="warning"))

    source = c.get("data", {}).get("source")
    code_repos = c.get("run", {}).get("code_repos") or []
    for field, path, _ in commands:
        if "data" in used_by[field] and source == "none":
            out.append(_err(field, w.line(path),
                            "The command uses {data}, but data.source is none, so {data} will be an empty folder.",
                            S("data", "source"), severity="warning"))
        if "code" in used_by[field] and not code_repos:
            out.append(_err(field, w.line(path),
                            "The command uses {code}, but run.code_repos lists no repo, so {code} will be an empty folder.",
                            S("run", "code_repos"), severity="warning"))
    # "A profile names a config file but its command has no {config}": judged against the command
    # each profile actually runs (its own, or run.command).
    plain_missing = False
    for pname, pv in profiles.items():
        if not (isinstance(pv, dict) and pv.get("config")):
            continue
        field = f"profiles.{pname}.command" if isinstance(pv.get("command"), str) else "run.command"
        if "config" in used_by.get(field, set()):
            continue
        if field == "run.command":
            plain_missing = True
            continue
        out.append(_err(field, w.line(("profiles", pname, "command")),
                        f"Profile {pname} names a config file, but its command has no {{config}}, so the script never sees it.",
                        S("run", "command"), severity="warning"))
    if plain_missing:
        out.append(_err("run.command", w.line(("run", "command")),
                        "A profile names a config file, but the command has no {config}, so your script never sees it.",
                        S("run", "command"), severity="warning"))
    libs = c.get("run", {}).get("private_libraries") or []
    if isinstance(libs, list) and isinstance(code_repos, list) and len(libs) + len(code_repos) > 4:
        out.append(_err("run.code_repos", w.line(("run", "code_repos")),
                        f"run.private_libraries and run.code_repos list {len(libs) + len(code_repos)} repos together, "
                        "but a project has four deploy-key slots (LIB_KEY_1 to LIB_KEY_4), one per repo.",
                        S("run", "code_repos")))

    ef = c.get("data", {}).get("expect_files")
    if isinstance(ef, list) and len(ef) == 2 and all(isinstance(x, int) for x in ef) and ef[0] > ef[1]:
        out.append(_err("data.expect_files", w.line(("data", "expect_files")),
                        f"The first number, {ef[0]}, is the minimum and can't be larger than the second, {ef[1]}.",
                        S("data", "expect_files")))
    if source in ("drive", "rclone") and ef is None:
        out.append(_err("data.expect_files", w.line(("data",)),
                        "Recommended for Drive or other storage: without it, a pattern that matches nothing (or everything) "
                        "is only noticed after the run.", S("data", "expect_files"), severity="warning"))

    pub = c.get("outputs", {}).get("publish")
    if isinstance(pub, list):
        seen = []
        for i, f in enumerate(pub):
            if not isinstance(f, str) or not f:
                continue
            top = f.split("/")[0]
            if top in RESERVED_FOLDERS:
                out.append(_err(f"outputs.publish[{i}]", w.line(("outputs", "publish")),
                                f'"{f}" is inside {top}/, which ODA keeps for {RESERVED_FOLDERS[top]}, '
                                "so a run may not write there.", S("outputs", "publish")))
                continue
            for g in seen:
                if f.startswith(g + "/") or g.startswith(f + "/"):
                    out.append(_err(f"outputs.publish[{i}]", w.line(("outputs", "publish")),
                                    f'"{f}" and "{g}" are one inside the other; list only the outer folder.',
                                    S("outputs", "publish")))
            seen.append(f)

    sched = c.get("schedule")
    if isinstance(sched, str) and sched not in ("daily", "weekly"):
        parts = sched.split()
        if len(parts) != 5 or not all(CRON_FIELD.match(x) for x in parts):
            out.append(_err("schedule", w.line(("schedule",)),
                            f'Found "{sched}", which is neither daily, weekly nor a five-field cron expression.',
                            S("schedule")))
    return out


def _normalize(c: dict, schema: dict) -> dict:
    c = copy.deepcopy(c)

    def fill(node, sub):
        for name, s in sub.get("properties", {}).items():
            if name not in node and "default" in s:
                node[name] = copy.deepcopy(s["default"])
            if isinstance(node.get(name), dict) and s.get("properties"):
                fill(node[name], s)
    fill(c, schema)
    if not c.get("profiles"):
        c["profiles"] = {"default": {}}
    c["profiles"] = {k: (v or {}) for k, v in c["profiles"].items()}
    c["run"].setdefault("install", None)
    return c


def validate_text(text: str) -> Result:
    schema = load_schema("oda")
    root = schema
    if not text.strip():
        return Result([Problem("error", "(whole file)", None, "The file is empty.",
                               root["x-expected"], "oda: 1\nname: my-project\nrun:\n  command: python run.py --out {out}\ndata:\n  source: none")])
    lines = text.splitlines()
    for i, line in enumerate(lines, 1):
        if "\t" in line[: len(line) - len(line.lstrip(" \t"))]:
            return Result([Problem("error", _guess_field(lines, i - 1), i, "This line is indented with a tab. YAML does not allow tabs for indentation.",
                                   "indentation made of spaces only, usually two per level",
                                   line.replace("\t", "  ").rstrip() + "    # spaces, not a tab")])
    try:
        node = yaml.compose(text, Loader=yaml.SafeLoader)
        data = yaml.safe_load(text)
    except yaml.YAMLError as ex:
        mark = getattr(ex, "problem_mark", None)
        return Result([Problem("error", _guess_field(text.splitlines(), mark.line) if mark and mark.line < len(text.splitlines()) else "(whole file)",
                               mark.line + 1 if mark else None,
                               f"This is not valid YAML: {getattr(ex, 'problem', None) or ex}.",
                               "key: value lines, indented with spaces, with lists in [brackets] or on '- ' lines",
                               "outputs:\n  commit: [\"summary/**\"]")])
    w = _Walker(node)
    if not isinstance(data, dict):
        return Result([Problem("error", "(whole file)", 1, f"Found {_describe(data)} where ODA expects a set of fields.",
                               root["x-expected"], "oda: 1\nname: my-project")])
    problems = [Problem("error", _fmt_path(p), line,
                        f"`{_fmt_path(p)}` appears more than once. YAML would keep only the last one, silently.",
                        "each field once", (_sub(schema, p) or {}).get("x-example", "oda: 1"))
                for p, line in w.dups]
    problems += _schema_problems(data, schema, w)
    if not any(p.severity == "error" for p in problems):
        problems += _semantic_problems(data, schema, w)
    problems.sort(key=lambda p: (p.line or 0, p.severity != "error"))
    res = Result(problems)
    if res.ok:
        res.config = _normalize(data, schema)
        res.default_profile = next(iter(res.config["profiles"]))
    return res


def validate_file(path: str | Path) -> Result:
    return validate_text(Path(path).read_text(encoding="utf-8"))
