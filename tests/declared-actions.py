#!/usr/bin/env python3
"""Refuse an action declaration of this repository that chuggy would refuse,
and with it every declaration of the commit.

usage: declared-actions.py ACTIONS
       declared-actions.py --fixtures FIXTURES

Chuggy accepts a report only for an action that a repository its project
binds declares, in `.chug/actions`, and it reads that directory whole: ONE
REFUSED DOCUMENT REFUSES EVERY DECLARATION OF ITS COMMIT. Nothing says so where
a report is sent, since a report of an action no repository declares is
answered as one of an action that does not exist. So one bad file here and
every report of this repository's actions is ignored, quietly. A worker here
cannot read chuggy, so its rules are restated, and they are these.

Every file whose name ends `.json`, at any depth below ACTIONS, is read, and
every other file is ignored. A `.json` file that is not directly in ACTIONS is
refused, and so is a symlink. There are at most 100 of them, and each is
UTF-8 of at most 65,536 code points. A document is a JSON object of exactly
the keys `version`, the number 1, `action` and `name`. `action` is 1 to 128
ASCII letters and digits, with `.`, `_` and `-` only between them. `name` is 1
to 256 code points, not blank once trimmed, with no character in
U+0000-U+001F, U+007F-U+009F or the surrogate range.

And two rules more, this repository's own: an `action` is its file's name
without `.json`, so a declaration is found by its name, and no action is named
twice. A key written twice in one object is refused as well, since which of
the two a reader keeps is the reader's.

WHAT THIS CANNOT SEE: an action's name is the project's, not the repository's.
A name another repository bound to the project already declares refuses every
declaration of this one, and those repositories are not in this tree.

With `--fixtures`, each directory of FIXTURES is a case: its `actions`
directory is read as ACTIONS is, and its `refused` file, where it has one,
holds a line the reading must print and then exit 1. A case without one must
pass.

Exit 0 clean, 1 on a finding, 2 when it could not run.
"""

import json
import os
import re
import sys
from pathlib import Path

FILES_MAX = 100
CODE_POINTS_MAX = 65_536
KEYS = {"version", "action", "name"}
ACTION = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")
ACTION_CHARS_MAX = 128
NAME_CHARS_MAX = 256
FORBIDDEN = re.compile("[\u0000-\u001f\u007f-\u009f\ud800-\udfff]")
# What JavaScript's String.prototype.trim removes that str.strip() keeps.
TRIMMED = "﻿"


class Duplicate(Exception):
    pass


def unique(pairs):
    keys = [key for key, _ in pairs]
    for key in keys:
        if keys.count(key) > 1:
            raise Duplicate(key)
    return dict(pairs)


def constant(text):
    raise ValueError(f"{text} is not JSON")


def document(path, where):
    """The findings of one file directly in ACTIONS, and the action it
    declares where that is one."""
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return [f"{where} is not UTF-8"], None
    if len(text) > CODE_POINTS_MAX:
        return [f"{where} is {len(text)} code points, over {CODE_POINTS_MAX}"], None
    try:
        value = json.loads(text, object_pairs_hook=unique, parse_constant=constant)
    except Duplicate as key:
        return [f"{where} writes the key {key} twice"], None
    except ValueError as error:
        return [f"{where} is not JSON: {error}"], None
    if not isinstance(value, dict):
        return [f"{where} is not a JSON object"], None
    findings = []
    for key in sorted(value.keys() - KEYS):
        findings.append(f"{where} has the key {key}, which is not one of {sorted(KEYS)}")
    for key in sorted(KEYS - value.keys()):
        findings.append(f"{where} has no {key}")
    version = value.get("version")
    if "version" in value and (isinstance(version, bool) or not isinstance(version, (int, float)) or version != 1):
        findings.append(f"{where} has the version {json.dumps(version)}, which is not 1")
    action = value.get("action")
    if "action" in value:
        if not isinstance(action, str) or len(action) > ACTION_CHARS_MAX or not ACTION.fullmatch(action):
            findings.append(
                f"{where} has the action {json.dumps(action)}, which is not 1 to {ACTION_CHARS_MAX} ASCII letters"
                " and digits with `.`, `_` and `-` only between them"
            )
            action = None
        elif action != path.name[: -len(".json")]:
            findings.append(f"{where} declares the action {action}, which is not its file's name")
    name = value.get("name")
    if "name" in value:
        if not isinstance(name, str) or not 1 <= len(name) <= NAME_CHARS_MAX:
            findings.append(f"{where} has the name {json.dumps(name)}, which is not 1 to {NAME_CHARS_MAX} code points")
        elif not name.strip().strip(TRIMMED).strip():
            findings.append(f"{where} has a name that is blank once trimmed")
        elif FORBIDDEN.search(name):
            findings.append(f"{where} has a name with a control character or half of a surrogate pair")
    return findings, action


def read(actions):
    """Every finding of the directory ACTIONS, a path relative to it each."""
    if not actions.is_dir():
        print(f"cannot run: {actions} is not a directory", file=sys.stderr)
        raise SystemExit(2)
    findings = []
    declared = {}
    files = []
    for directory, directories, names in os.walk(actions):
        # A symlinked directory is listed beside the directories and not
        # walked into; git keeps it as a link and chuggy reads it as one.
        for entry in sorted(directories + names):
            path = Path(directory) / entry
            if not entry.endswith(".json") or (path.is_dir() and not path.is_symlink()):
                continue
            files.append(path)
    if len(files) > FILES_MAX:
        findings.append(f"there are {len(files)} files ending .json, over {FILES_MAX}")
    for path in sorted(files):
        where = path.relative_to(actions).as_posix()
        if path.is_symlink():
            findings.append(f"{where} is a symlink")
            continue
        if path.parent != actions:
            findings.append(f"{where} is not directly in the directory")
            continue
        found, action = document(path, where)
        findings += found
        if action is not None:
            declared.setdefault(action, []).append(where)
    for action, wheres in sorted(declared.items()):
        if len(wheres) > 1:
            findings.append(f"the action {action} is declared by {', '.join(wheres)}")
    return findings


def fixtures(root):
    failures = []
    cases = sorted(path for path in root.iterdir() if path.is_dir())
    if not cases:
        print(f"cannot run: {root} holds no case", file=sys.stderr)
        raise SystemExit(2)
    for case in cases:
        findings = read(case / "actions")
        expected = case / "refused"
        line = expected.read_text(encoding="utf-8").strip() if expected.exists() else None
        if line is None and findings:
            failures.append(f"{case.name}: expected no finding, read {findings}")
        elif line is not None and line not in findings:
            failures.append(f"{case.name}: expected the finding {line!r}, read {findings}")
        else:
            print(f"{case.name}: {'refused: ' + line if line else 'accepted'}")
    return failures


def main(argv):
    if len(argv) == 2:
        findings = read(Path(argv[1]))
        for finding in findings:
            print(finding)
        if findings:
            print("chuggy would refuse every action this commit declares", file=sys.stderr)
            return 1
        return 0
    if len(argv) == 3 and argv[1] == "--fixtures":
        failures = fixtures(Path(argv[2]))
        for failure in failures:
            print(failure, file=sys.stderr)
        return 1 if failures else 0
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
