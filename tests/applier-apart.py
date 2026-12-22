#!/usr/bin/env python3
"""What a run applies to production is changed on the plan `azure` alone, and
never with what applies it: .chug/tasks/applier-apart.sh and the catalog's
`ci` and `ci-azure`.

    python3 -I tests/applier-apart.py <repository root> <work directory>

Needs python3, git, dash and tar, and no PyYAML. Each case is named, and a
failure prints its name.

THE CATALOG (`catalog:` cases): `ci` runs ci.sh and then LINE("other"), and
`ci-azure` ci.sh and then LINE("azure"), LINE written out below: main's
applier-apart.sh, fetched from `origin main`, never the checkout's.

THE LISTS ARE THE TREE'S (`lists:` cases): every file `apply-scripts` carries
(cluster/aks/azure-apply/kustomization.yaml, read by regex and normalised) but
../settings.py is among WHAT APPLIES below; every `!/` path `fabric-azure`
keeps (source.yaml) is among WHAT IT APPLIES; and the one path it keeps outside
infra/azure is settings.py. The run cases then hold the script to both lists.

THE RUN. Each case runs a workload's own `commands[1]` under `dash -eu`, with a
symbolic link `sh` to dash first on PATH, in a clone of an `origin` holding
this tree's .chug/tasks, its build-triggers, and a stub at every other path a
case touches. The ticket is committed on origin's main unless it says
otherwise.

`ci-azure:` cases. Refused (1), naming both sides: the ticket's own
applier-apart.sh made to pass with a balanced echo, with guard.py and
infra/azure, and it never runs; each path of WHAT APPLIES with infra/azure;
settings.py with guard.py; a trigger list with a new line naming
RUNS_NAMESPACE=chuggy-apply, one naming SOURCE=fabric-azure, the `apply-azure`
line changed or removed, each with infra/azure; a file renamed from
infra/azure into cluster/aks/azure-apply; paths with spaces on both sides; and
infra/azure stacked on an unlanded guard.py change. Clean (0): infra/azure
alone, the applier alone, infra/azure with settings.py, another trigger line
changed with infra/azure, and infra/azure where main changed guard.py since the
ticket began.

`ci:` cases. Refused (1), naming `plan azure`: infra/azure alone, settings.py
alone, a file renamed out of infra/azure, and the ticket's own applier-apart.sh
with infra/azure. Clean (0): the applier alone, and nothing.

`cannot run:` cases (2): the mode `approved`, a commit not here, and a commit
sharing no history with HEAD.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
WORK = Path(sys.argv[2]).resolve()
DASH = shutil.which("dash")
if DASH is None:
    sys.exit("applier-apart: cannot run: dash is not on PATH")

failures = []


def check(name, condition, message=""):
    if not condition:
        failures.append(f"{name}: {message}" if message else name)


def LINE(mode):
    return (
        "git fetch --quiet --no-tags origin main; "
        "main=$(git rev-parse --verify 'FETCH_HEAD^{commit}'); "
        "tasks=$(mktemp -d); "
        'git archive "$main" .chug/tasks | tar -x -C "$tasks"; '
        f'sh "$tasks/.chug/tasks/applier-apart.sh" {mode} "$main"'
    )


# THE CATALOG.

workloads = json.loads((ROOT / ".chug/configurations/chuggy-fabric.json").read_text())[
    "configuration"]["workloads"]
for workload, mode in (("ci", "other"), ("ci-azure", "azure")):
    commands = workloads.get(workload, {}).get("commands")
    check(f"catalog: {workload}", commands == [".chug/tasks/ci.sh", LINE(mode)], f"commands: {commands}")


# THE LISTS.

TRIGGERS = "cluster/aks/build-system/runs/build-triggers"
APPLIER = sorted(
    p.relative_to(ROOT).as_posix() for p in (ROOT / "cluster/aks/azure-apply").rglob("*") if p.is_file()
)
WHAT_APPLIES = APPLIER + [
    "cluster/build-system/fetch.sh",
    "cluster/build-system/report.sh",
    "cluster/aks/flux/azure-apply.yaml",
    "cluster/aks/build-system/run-trigger.sh",
    "cluster/aks/build-system/triggers.sh",
    "cluster/aks/build-system/plan-trigger.sh",
    ".chug/configurations/chuggy-fabric.json",
    ".chug/tasks/ci.sh",
    ".chug/prompts/review.md",
]
SETTINGS = "cluster/aks/settings.py"
INFRA = "infra/azure/main.tf"

name = "lists: apply-scripts"
kustomization = (ROOT / "cluster/aks/azure-apply/kustomization.yaml").read_text()
match = re.search(r"- name: apply-scripts\n(?:.*\n)*?\s+files:\n((?:\s+- \S+\n)+)", kustomization)
check(name, match is not None, "no files of apply-scripts found")
carried = [os.path.normpath(f"cluster/aks/azure-apply/{f}") for f in re.findall(r"- (\S+)", match[1])] if match else []
check(name, SETTINGS in carried, f"settings.py is not carried: {carried}")
check(name, len(carried) > 1, f"carried: {carried}")
for path in carried:
    if path != SETTINGS:
        check(name, path in WHAT_APPLIES, f"{path} is carried and not among what applies")
        check(name, (ROOT / path).is_file(), f"{path} is not a file here")
for path in WHAT_APPLIES:
    check("lists: what applies", (ROOT / path).is_file(), f"{path} is not a file here")

name = "lists: fabric-azure"
kept = re.findall(r"^\s*!/(\S+)$", (ROOT / "cluster/aks/azure-apply/source.yaml").read_text(), re.M)
check(name, sorted(kept) == sorted(["infra/azure/", SETTINGS]), f"kept: {kept}")
check(name, [k for k in kept if not k.startswith("infra/azure/")] == [SETTINGS],
      f"kept outside infra/azure: {kept}")
WHAT_IT_APPLIES = [INFRA if k.endswith("/") else k for k in kept]
check(name, all(p.startswith(k) for p, k in zip(WHAT_IT_APPLIES, kept)), "a kept path has no case")


# THE RUN.

WORK.mkdir(parents=True, exist_ok=True)
FAKES = WORK / "fakes"
FAKES.mkdir()
(FAKES / "sh").symlink_to(DASH)
(WORK / "home").mkdir()
(WORK / "tmp").mkdir()
GIT_ENV = {
    "HOME": str(WORK / "home"), "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "TMPDIR": str(WORK / "tmp"),
    "PATH": f"{FAKES}:{os.environ['PATH']}",
}


def git(where, *arguments):
    return subprocess.run(["git", "-C", str(where), *arguments], env=GIT_ENV, check=True,
                          capture_output=True, text=True).stdout.strip()


ORIGIN = WORK / "origin"
shutil.copytree(ROOT / ".chug/tasks", ORIGIN / ".chug/tasks")
for relative in [TRIGGERS]:
    (ORIGIN / relative).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / relative, ORIGIN / relative)
for relative in WHAT_APPLIES + WHAT_IT_APPLIES:
    target = ORIGIN / relative
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("stub\n")
subprocess.run(["git", "init", "-q", "-b", "main", str(ORIGIN)], env=GIT_ENV, check=True)
git(ORIGIN, "add", "-A")
git(ORIGIN, "commit", "-q", "-m", "main")
STUB = "echo \"the ticket's script ran\"\nexit 0\n"
counter = 0


def touch(checkout, relative):
    path = checkout / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as file:
        file.write("# the ticket's\n")


def edit_triggers(change):
    def edit(checkout):
        path = checkout / TRIGGERS
        path.write_text(change(path.read_text()))
    return edit


def clone(*changes, commit=True):
    """A ticket's checkout on origin's main, each change a path given a line or
    a function of the checkout, committed."""
    global counter
    counter += 1
    checkout = WORK / "checkouts" / str(counter)
    subprocess.run(["git", "clone", "-q", str(ORIGIN), str(checkout)], env=GIT_ENV, check=True)
    git(checkout, "checkout", "-q", "-b", "ticket")
    for change in changes:
        change(checkout) if callable(change) else touch(checkout, change)
    if commit:
        git(checkout, "add", "-A", "--force")
        git(checkout, "commit", "-q", "--allow-empty", "-m", "ticket")
    return checkout


def run(workload, checkout):
    command = workloads.get(workload, {}).get("commands", ["", "false"])[1]
    result = subprocess.run([DASH, "-eu", "-c", command], cwd=checkout, env=GIT_ENV,
                            capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


def expect(name, workload, checkout, status, applies=(), applied=(), says=None):
    code, printed = run(workload, checkout)
    check(name, code == status, f"exit {code}, not {status}: {printed}")
    check(name, "the ticket's script ran" not in printed, "the ticket's applier-apart.sh ran")
    if says:
        check(name, says in printed, f"does not say {says!r}: {printed}")
    for path in applies:
        check(name, f"\n  applies: {path}\n" in f"\n{printed}", f"does not name {path} as applying: {printed}")
    for path in applied:
        check(name, f"\n  applied: {path}\n" in f"\n{printed}", f"does not name {path} as applied: {printed}")
    return printed


BOTH = "applier-apart: this change touches both what applies infra/azure and what it applies"
PLAN_AZURE = "file it on the plan azure"
GUARD = "cluster/aks/azure-apply/guard.py"


def stub_check(checkout):
    (checkout / ".chug/tasks/applier-apart.sh").write_text(STUB)


def rename(source, target):
    def move(checkout):
        (checkout / target).parent.mkdir(parents=True, exist_ok=True)
        git(checkout, "mv", source, target)
    return move


# ci-azure.

expect("ci-azure: the ticket's own check, the guard and infra/azure", "ci-azure",
       clone(stub_check, GUARD, INFRA), 1, applies=[".chug/tasks/applier-apart.sh", GUARD], applied=[INFRA],
       says=BOTH)
expect("ci-azure: infra/azure alone", "ci-azure", clone(INFRA), 0)
expect("ci-azure: the applier alone", "ci-azure", clone(GUARD), 0)
expect("ci-azure: infra/azure with settings.py", "ci-azure", clone(INFRA, SETTINGS), 0)
for path in WHAT_APPLIES:
    expect(f"ci-azure: {path} with infra/azure", "ci-azure", clone(path, INFRA), 1,
           applies=[path], applied=[INFRA], says=BOTH)
expect("ci-azure: settings.py with the guard", "ci-azure", clone(SETTINGS, GUARD), 1,
       applies=[GUARD], applied=[SETTINGS], says=BOTH)

NEW_LINE = "extra run-trigger.sh {} KIND=pipelineruns TASK=x RUN_MANIFEST=/runs/x.yaml\n"
for label, change in (
    ("a new line naming RUNS_NAMESPACE=chuggy-apply",
     lambda text: text + NEW_LINE.format("SOURCE=elsewhere RUNS_NAMESPACE=chuggy-apply")),
    ("a new line naming SOURCE=fabric-azure", lambda text: text + NEW_LINE.format("SOURCE=fabric-azure")),
    ("the apply-azure line changed", lambda text: text.replace("NO_RETRY=true", "NO_RETRY=false")),
    ("the apply-azure line removed",
     lambda text: "".join(l for l in text.splitlines(True) if not l.startswith("apply-azure "))),
):
    expect(f"ci-azure: {label}, with infra/azure", "ci-azure", clone(edit_triggers(change), INFRA), 1,
           applies=[TRIGGERS], applied=[INFRA], says=BOTH)
expect("ci-azure: another trigger line changed, with infra/azure", "ci-azure",
       clone(edit_triggers(lambda text: text.replace("chug-gy/web", "chug-gy/website")), INFRA), 0)

expect("ci-azure: a rename from infra/azure into the applier", "ci-azure",
       clone(rename(INFRA, "cluster/aks/azure-apply/main.tf")), 1,
       applies=["cluster/aks/azure-apply/main.tf"], applied=[INFRA], says=BOTH)
expect("ci-azure: paths with spaces", "ci-azure",
       clone("infra/azure/a file.tf", "cluster/aks/azure-apply/a file.yaml"), 1,
       applies=["cluster/aks/azure-apply/a file.yaml"], applied=["infra/azure/a file.tf"], says=BOTH)

name = "ci-azure: main changed the guard since the ticket began"
checkout = clone(INFRA)
touch(ORIGIN, GUARD)
git(ORIGIN, "commit", "-q", "-am", "main moves")
expect(name, "ci-azure", checkout, 0)
git(ORIGIN, "reset", "-q", "--hard", "HEAD~1")

name = "ci-azure: stacked on an unlanded guard change"
checkout = clone(GUARD)
touch(checkout, INFRA)
git(checkout, "add", "-A")
git(checkout, "commit", "-q", "-m", "the stacked ticket")
expect(name, "ci-azure", checkout, 1, applies=[GUARD], applied=[INFRA], says=BOTH)

# ci.

expect("ci: infra/azure alone", "ci", clone(INFRA), 1, applied=[INFRA], says=PLAN_AZURE)
expect("ci: settings.py alone", "ci", clone(SETTINGS), 1, applied=[SETTINGS], says=PLAN_AZURE)
expect("ci: a rename out of infra/azure", "ci", clone(rename(INFRA, "elsewhere/main.tf")), 1,
       applied=[INFRA], says=PLAN_AZURE)
expect("ci: the ticket's own check with infra/azure", "ci", clone(stub_check, INFRA), 1,
       applied=[INFRA], says=PLAN_AZURE)
expect("ci: the applier alone", "ci", clone(GUARD), 0)
expect("ci: nothing", "ci", clone(), 0)

# cannot run.

SCRIPT = ROOT / ".chug/tasks/applier-apart.sh"
MAIN = git(ORIGIN, "rev-parse", "HEAD")
checkout = clone(INFRA)
git(checkout, "checkout", "-q", "--orphan", "unrelated")
git(checkout, "commit", "-q", "-m", "unrelated")
UNRELATED = git(checkout, "rev-parse", "HEAD")
git(checkout, "checkout", "-q", "ticket")
for name, arguments in (
    ("cannot run: the mode approved", ["approved", MAIN]),
    ("cannot run: a commit not here", ["other", "0" * 40]),
    ("cannot run: no common history", ["azure", UNRELATED]),
    ("cannot run: one argument", ["azure"]),
):
    result = subprocess.run([DASH, str(SCRIPT), *arguments], cwd=checkout, env=GIT_ENV,
                            capture_output=True, text=True)
    check(name, result.returncode == 2 and "cannot run:" in result.stderr,
          f"exit {result.returncode}: {result.stdout}{result.stderr}")

for failure in failures:
    print(f"applier-apart: {failure}", file=sys.stderr)
if failures:
    sys.exit(1)
print("applier-apart: infra/azure and what applies it are changed apart")
