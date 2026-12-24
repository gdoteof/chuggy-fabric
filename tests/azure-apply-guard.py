#!/usr/bin/env python3
"""The guard that decides whether a merged plan of infra/azure may be applied.

    azure-apply-guard.py <repository root>

Runs cluster/aks/azure-apply/guard.py as the applier will, over the plans in
tests/azure-apply-guard/, written to the shape `terraform show -json` documents,
with an approvals answer where a case gives one and the commit COMMIT, and
calls its `refusals` with approved (address, effect) pairs. Every `before` and
`after` in a plan here holds a value marked SECRET-BEFORE-OR-AFTER, and no
line the guard prints may carry one.

WHAT IS APPROVED. `approved_of` reads chuggy's answer to approvals.py: a whole
answer approves its pairs whether `complete` is false or true, at 512 items
and 64 exclusions; anything else approves nothing, with a reason. A Delete or
a Replace passes only with its address and its effect approved together, and
never where PROTECTED, BY_HAND or another rule refuses it first.

PROTECTED and BY_HAND are written out below as well as in the guard, so a
change to either list is a change to this file, and each must name a resource
infra/azure declares, so a rename there fails here until the list follows it.

SETTINGS.PY IS READ AS DATA. The guard is copied beside a settings.py whose
code writes a marker file before and after its SETTINGS: its outputs are still
the real file's, it allows create.json, and the marker never exists. SETTINGS
assigned twice, built by a call, or holding a value that is not a string is a
ValueError, and run on the one built by a call the guard exits 1 with
`refused: settings.py: cannot be read as data: ValueError`.
"""

import copy
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(sys.argv[1])
GUARD = ROOT / "cluster/aks/azure-apply/guard.py"
PLANS = ROOT / "tests/azure-apply-guard"
SECRET = "SECRET-BEFORE-OR-AFTER"
RETIRED = "azurerm_key_vault_secret.retired"
COMMIT = "c" * 40

PROTECTED = {
    "azurerm_kubernetes_cluster.main",
    "azurerm_user_assigned_identity.aks",
    "azurerm_role_assignment.aks_nodes_subnet",
    "azurerm_role_assignment.aks_egress",
    "azurerm_public_ip.egress",
    "azurerm_resource_group.main",
    "azurerm_virtual_network.main",
    "azurerm_subnet.nodes",
    "azurerm_subnet.endpoints",
    "azurerm_private_endpoint.main",
    "azurerm_private_dns_zone.endpoint",
    "azurerm_private_dns_zone_virtual_network_link.endpoint",
}
BY_HAND = {
    "azurerm_role_definition.cost_reader",
    "azurerm_role_definition.records_writer",
    "azurerm_role_assignment.spend_check",
    "azurerm_management_lock.delete",
}

failures = []


def check(condition, message):
    if not condition:
        failures.append(message)


spec = importlib.util.spec_from_file_location("guard", GUARD)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
OUTPUTS = guard.settings_outputs()


def run(path, answer=None):
    with tempfile.TemporaryDirectory() as scratch:
        given = Path(scratch) / "approvals.json"
        if answer is not None:
            given.write_text(answer)
        result = subprocess.run(
            [sys.executable, "-I", str(GUARD), str(path), str(given), COMMIT],
            capture_output=True, text=True,
        )
    check(SECRET not in result.stdout + result.stderr, f"{path.name}: printed a before or after value")
    return result.returncode, result.stdout.splitlines()


# The lists.
check(guard.PROTECTED == PROTECTED, f"PROTECTED is {sorted(guard.PROTECTED)}")
check(guard.BY_HAND == BY_HAND, f"BY_HAND is {sorted(guard.BY_HAND)}")
check(not PROTECTED & BY_HAND, "an entry is in both lists")
declared = {
    f"{kind}.{name}"
    for path in sorted((ROOT / "infra/azure").glob("*.tf"))
    for kind, name in re.findall(r'^resource\s+"([^"]+)"\s+"([^"]+)"', path.read_text(), re.M)
}
for entry in sorted(PROTECTED | BY_HAND):
    check(entry in declared, f"{entry} is not declared in infra/azure/*.tf")

# The guard reads the outputs settings.py renders from, not a copy.
settings_spec = importlib.util.spec_from_file_location("settings", ROOT / "cluster/aks/settings.py")
settings = importlib.util.module_from_spec(settings_spec)
settings_spec.loader.exec_module(settings)
check(OUTPUTS == set(settings.SETTINGS.values()), "the guard's outputs are not settings.py's")

# Each plan: its exit, and the rule of each line it prints.
EXPECTED = {
    "create.json": (0, []),
    "update.json": (0, []),
    "delete.json": (1, ["a Delete that is not approved"]),
    "replace-delete-first.json": (1, ["a Replace that is not approved"]),
    "replace-create-first.json": (1, ["a Replace that is not approved"]),
    "deposed.json": (1, ["a Delete that is not approved"]),
    "forget.json": (1, ["an action set the guard does not allow"]),
    "unknown-action.json": (1, ["an action set the guard does not allow"]),
    "errored.json": (1, ["`errored` is true"]),
    "incomplete.json": (1, ["`complete` is false"]),
    "module.json": (1, ["a resource in a module"]),
    "missing-output.json": (1, ["output `postgres_fqdn` is missing"]),
    "action.json": (1, ["`action_invocations` is not empty"]),
}
check(sorted(p.name for p in PLANS.glob("*.json")) == sorted(EXPECTED), "the plans are not the cases")
for name, (status, rules) in EXPECTED.items():
    code, lines = run(PLANS / name)
    check(code == status, f"{name}: exit {code}, not {status}")
    refused = [line for line in lines if line.startswith("refused: ")]
    check([line.rsplit(": ", 1)[1] for line in refused] == rules, f"{name}: printed {lines}")
    for line in refused:
        if not line.startswith("refused: plan: "):
            check(RETIRED in line or "module." in line, f"{name}: names no address: {line}")
            check(re.search(r' \[("[^"]+"(, )?)+\]: ', line), f"{name}: names no actions: {line}")

# A delete, either replace and a deposed object pass with their address and
# effect approved together, and only so: not another address, not the other
# effect, not the bare address. forget and an unknown action pass with
# nothing approved.
EVERY_PAIR = frozenset({(RETIRED, "Delete"), (RETIRED, "Replace")})
for name, named, other in (
    ("delete.json", "Delete", "Replace"),
    ("replace-delete-first.json", "Replace", "Delete"),
    ("replace-create-first.json", "Replace", "Delete"),
    ("deposed.json", "Delete", "Replace"),
):
    plan = json.loads((PLANS / name).read_text())
    check(guard.refusals(plan, OUTPUTS, frozenset({(RETIRED, named)})) == [], f"{name}: refused when approved")
    for given in (frozenset({(RETIRED + "[0]", named)}), frozenset({(RETIRED, other)}), frozenset({RETIRED})):
        found = guard.refusals(plan, OUTPUTS, given)
        check([rule for _, _, rule in found] == [f"a {named} that is not approved"],
              f"{name}: approved by {sorted(given)}: {found}")
for name in ("forget.json", "unknown-action.json"):
    plan = json.loads((PLANS / name).read_text())
    found = guard.refusals(plan, OUTPUTS, EVERY_PAIR | {RETIRED})
    check([rule for _, _, rule in found] == ["an action set the guard does not allow"],
          f"{name}: with every pair approved: {found}")

# Not a JSON object, or not JSON.
with tempfile.TemporaryDirectory() as scratch:
    for name, text in (("list.json", "[]"), ("text.json", "not json"), ("absent.json", None)):
        path = Path(scratch) / name
        if text is not None:
            path.write_text(text)
        code, lines = run(path)
        refused = [line for line in lines if line.startswith("refused: ")]
        check(code == 1 and refused and refused[0].startswith("refused: plan: "), f"{name}: {code} {lines}")

# What a plan carries out or puts off outside `resource_changes` refuses it
# whole, whatever its shape; an absent, null or empty list does not.
for key in ("action_invocations", "deferred_action_invocations", "deferred_changes"):
    for held in ([{"address": "action.azapi_resource_action.stop"}], {"0": {}}, "x", False):
        found = guard.refusals(dict(json.loads((PLANS / "update.json").read_text()), **{key: held}),
                               OUTPUTS, EVERY_PAIR)
        check(found == [("plan", None, f"`{key}` is not empty")], f"{key} {held!r}: {found}")
    for held in ([], None):
        found = guard.refusals(dict(json.loads((PLANS / "update.json").read_text()), **{key: held}), OUTPUTS)
        check(found == [], f"{key} {held!r}: {found}")

# Every listed entry, under each instance key, refused on create, update,
# delete, replace and a move in either direction, approved or not; allowed
# only as an unmoved no-op.
base = json.loads((PLANS / "update.json").read_text())


def change(address, actions, previous=None):
    kind, name = re.sub(r"\[.*\]$", "", address).split(".")
    entry = {
        "address": address, "mode": "managed", "type": kind, "name": name,
        "change": {"actions": actions, "before": {"v": SECRET}, "after": {"v": SECRET}},
    }
    if previous is not None:
        entry["previous_address"] = previous
    return entry


def with_changes(*changes):
    plan = copy.deepcopy(base)
    plan["resource_changes"] = [plan["resource_changes"][0], *changes]
    return plan


every = []
for rule, listed in (("PROTECTED", PROTECTED), ("BY_HAND", BY_HAND)):
    for entry in sorted(listed):
        for address in (entry, f'{entry}["vault"]', f"{entry}[0]"):
            check(guard.refusals(with_changes(change(address, ["no-op"])), OUTPUTS) == [],
                  f"{address}: refused as an unmoved no-op")
            kind = entry.split(".")[0]
            cases = [change(address, a) for a in (["create"], ["update"], ["delete"],
                                                  ["delete", "create"], ["create", "delete"])]
            cases += [
                change(address, ["no-op"], previous=f"{kind}.elsewhere"),
                change(address, ["update"], previous=f"{kind}.elsewhere"),
                change(f"{kind}.elsewhere", ["no-op"], previous=address),
                change(f"{kind}.elsewhere", ["update"], previous=address),
            ]
            for case in cases:
                every.append(case)
                approved = frozenset(
                    (address, named)
                    for address in (case["address"], case.get("previous_address", ""))
                    for named in ("Delete", "Replace")
                )
                for given in (frozenset(), approved):
                    found = guard.refusals(with_changes(case), OUTPUTS, given)
                    check(len(found) == 1 and found[0][2].startswith(f"{rule}:"),
                          f"{case['address']} {case['change']['actions']} from "
                          f"{case.get('previous_address')} approved={bool(given)}: {found}")

# All of them in one plan, run: one line each, and no value printed.
with tempfile.TemporaryDirectory() as scratch:
    path = Path(scratch) / "listed.json"
    path.write_text(json.dumps(with_changes(*every)))
    pairs = sorted({(c[key], named)
                    for c in every for key in ("address", "previous_address") if key in c
                    for named in ("Delete", "Replace")})
    check(len(pairs) <= 512, f"listed: {len(pairs)} pairs, more than an answer holds")
    answer = {"commit": COMMIT, "complete": False, "excluded": [],
              "approved": [{"ticket": 1, "subject": a, "effect": e} for a, e in pairs]}
    code, lines = run(path, json.dumps(answer))
    refused = [line for line in lines if line.startswith("refused: ")]
    check(code == 1 and len(refused) == len(every), f"listed: exit {code}, {len(refused)} refusals of {len(every)}")
    check(lines[:1] == [f"approved: {len(pairs)} Delete and Replace subjects, by chuggy at {COMMIT}"],
          f"listed: {lines[:1]}")

# The effect each set of actions names in chuggy's change summary.
for actions, named in (
    (["create"], "Create"), (["update"], "Update"), (["delete"], "Delete"),
    (["delete", "create"], "Replace"), (["create", "delete"], "Replace"), (["no-op"], None),
):
    check(guard.effect(actions) == named, f"effect({actions}) is {guard.effect(actions)!r}")
for actions in (["forget"], ["read"], ["obliterate"], [], ["delete", "update"], None):
    try:
        guard.effect(actions)
        failures.append(f"effect({actions}) mapped")
    except ValueError:
        pass

# What chuggy approved: a whole answer approves its pairs; anything else
# approves nothing, and says why.


def item(ticket=7, subject=RETIRED, named="Delete", **extra):
    return {"ticket": ticket, "subject": subject, "effect": named, **extra}


def answer(**fields):
    whole = {
        "commit": COMMIT,
        "approved": [item(), item(ticket=8, named="Replace", subject="azurerm_key_vault.main")],
        "excluded": [{"ticket": 3, "why": "AncestryUnknown"}],
        "complete": False,
    }
    whole.update(fields)
    return json.dumps(whole)


PAIRS = frozenset({(RETIRED, "Delete"), ("azurerm_key_vault.main", "Replace")})
for label, text, pairs in (
    ("complete false", answer(), PAIRS),
    ("complete true", answer(complete=True), PAIRS),
    ("nothing approved", answer(approved=[], excluded=[]), frozenset()),
    ("512 items", answer(approved=[item(subject=f"azurerm_key_vault_secret.s{i}") for i in range(512)]),
     frozenset((f"azurerm_key_vault_secret.s{i}", "Delete") for i in range(512))),
    ("64 exclusions", answer(excluded=[{"ticket": i + 1, "why": why} for i, why in enumerate(
        ["AncestryUnknown", "SummaryUnavailable", "SummaryUnreadable", "ApprovalUntied"] * 16)]), PAIRS),
    ("the largest ticket", answer(approved=[item(ticket=2**53 - 1)]), frozenset({(RETIRED, "Delete")})),
):
    got, why = guard.approved_of(text, COMMIT)
    check(got == pairs and why is None, f"approved_of, {label}: {sorted(got)}, {why}")

whole = json.loads(answer())
for label, text, commit in (
    ("another commit", answer(commit="d" * 40), COMMIT),
    ("an uppercase commit in the answer", answer(commit="C" * 40), COMMIT),
    ("an uppercase commit as the run's", answer(commit="C" * 40), "C" * 40),
    ("a short commit as the run's", answer(commit="c" * 39), "c" * 39),
    ("a 64-hex commit as the run's", answer(commit="c" * 64), "c" * 64),
    ("a key too many", answer(more=1), COMMIT),
    ("a key too few", json.dumps({k: v for k, v in whole.items() if k != "excluded"}), COMMIT),
    ("complete \"false\"", answer(complete="false"), COMMIT),
    ("complete 0", answer(complete=0), COMMIT),
    ("a Create", answer(approved=[item(named="Create")]), COMMIT),
    ("an Update", answer(approved=[item(named="Update")]), COMMIT),
    ("an effect not a string", answer(approved=[item(named=["Delete"])]), COMMIT),
    ("an item's extra key", answer(approved=[item(why="x")]), COMMIT),
    ("an item's key missing", answer(approved=[{"ticket": 7, "subject": RETIRED}]), COMMIT),
    ("an empty subject", answer(approved=[item(subject="")]), COMMIT),
    ("a subject not a string", answer(approved=[item(subject=["x"])]), COMMIT),
    ("a ticket of 0", answer(approved=[item(ticket=0)]), COMMIT),
    ("a ticket of True", answer(approved=[item(ticket=True)]), COMMIT),
    ("a ticket of \"7\"", answer(approved=[item(ticket="7")]), COMMIT),
    ("a ticket of 7.0", answer(approved=[item(ticket=7.0)]), COMMIT),
    ("a ticket past 2**53 - 1", answer(approved=[item(ticket=2**53)]), COMMIT),
    ("an excluded ticket of 0", answer(excluded=[{"ticket": 0, "why": "AncestryUnknown"}]), COMMIT),
    ("an unknown why", answer(excluded=[{"ticket": 3, "why": "Unknown"}]), COMMIT),
    ("a why not a string", answer(excluded=[{"ticket": 3, "why": ["AncestryUnknown"]}]), COMMIT),
    ("an exclusion's extra key", answer(excluded=[{"ticket": 3, "why": "AncestryUnknown", "x": 1}]), COMMIT),
    ("514 items", answer(approved=[item(subject=f"azurerm_key_vault_secret.s{i}") for i in range(514)]), COMMIT),
    ("513 items", answer(approved=[item(subject=f"azurerm_key_vault_secret.s{i}") for i in range(513)]), COMMIT),
    ("65 exclusions", answer(excluded=[{"ticket": i + 1, "why": "AncestryUnknown"} for i in range(65)]), COMMIT),
    ("approved a dict", answer(approved={"0": item()}), COMMIT),
    ("excluded a dict", answer(excluded={}), COMMIT),
    ("an item not an object", answer(approved=[[7, RETIRED, "Delete"]]), COMMIT),
    ("no file", None, COMMIT),
    ("{", "{", COMMIT),
    ("[]", "[]", COMMIT),
    ("an empty file", "", COMMIT),
):
    got, why = guard.approved_of(text, commit)
    check(got == frozenset() and isinstance(why, str) and why, f"approved_of, {label}: {sorted(got)}, {why!r}")

# The command line: chuggy's answer allows a Delete it approves, printing it,
# and not a Replace it approves only as a Delete; another commit's answer
# approves nothing.
approved_delete = answer(approved=[item()])
code, lines = run(PLANS / "delete.json", approved_delete)
check(code == 0 and lines == [
    f"approved: 1 Delete and Replace subjects, by chuggy at {COMMIT}",
    f"allowed: {RETIRED} Delete, approved",
    "allowed: the plan may be applied",
], f"delete.json, approved: exit {code}: {lines}")
code, lines = run(PLANS / "replace-delete-first.json", approved_delete)
check(code == 1 and [line for line in lines if line.startswith("refused: ")]
      == [f'refused: {RETIRED} ["delete", "create"]: a Replace that is not approved'],
      f"replace approved as a Delete: exit {code}: {lines}")
code, lines = run(PLANS / "delete.json", answer(commit="d" * 40, approved=[item()]))
check(code == 1 and lines[:1] == ["approved: nothing, because the answer is of another commit"],
      f"delete.json, another commit's answer: exit {code}: {lines}")
code, lines = run(PLANS / "create.json")
check(code == 0 and lines[0].startswith("approved: nothing, because "), f"create.json, no answer: {lines}")
for arguments in ([], [str(PLANS / "create.json")], [str(PLANS / "create.json"), "/nonexistent"],
                  [str(PLANS / "create.json"), "/nonexistent", COMMIT, "more"]):
    result = subprocess.run([sys.executable, "-I", str(GUARD), *arguments], capture_output=True, text=True)
    check(result.returncode == 1 and not result.stdout, f"{len(arguments)} arguments: {result.returncode} {result.stdout}")

# settings.py is read as data: none of its code runs, and a SETTINGS that is
# not one literal dict of str to str is refused.
with tempfile.TemporaryDirectory() as scratch:
    scratch = Path(scratch)
    (scratch / "azure-apply").mkdir()
    copied = scratch / "azure-apply/guard.py"
    copied.write_text(GUARD.read_text())
    marker = scratch / "ran"
    real = (ROOT / "cluster/aks/settings.py").read_text()
    literal = re.search(r"^SETTINGS = \{.*?^\}$", real, re.M | re.S)[0]
    planted = (
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('before')\n"
        f"{literal}\nPath({str(marker)!r}).write_text('after')\n"
    )
    settings_path = scratch / "settings.py"

    def copied_guard():
        spec = importlib.util.spec_from_file_location("copied_guard", copied)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    settings_path.write_text(planted)
    try:
        check(copied_guard().settings_outputs() == OUTPUTS, "data: the outputs are not settings.py's")
    except Exception as error:
        failures.append(f"data: settings_outputs raised {type(error).__name__}")
    result = subprocess.run([sys.executable, "-I", str(copied), str(PLANS / "create.json"),
                             str(scratch / "no-answer.json"), COMMIT], capture_output=True, text=True)
    check(result.returncode == 0, f"data: create.json exit {result.returncode}: {result.stdout}{result.stderr}")
    check(not marker.exists(), "data: settings.py's code ran")

    body = literal.split("{", 1)[1].rsplit("}", 1)[0]
    for label, text in (
        ("assigned twice", f"{literal}\n{literal}\n"),
        ("built by a call", f"SETTINGS = dict(**{{{body}}})\n"),
        ("a value not a string", literal.replace("{", "{\n    'NUMBER': 1,", 1) + "\n"),
    ):
        settings_path.write_text(text)
        try:
            copied_guard().settings_outputs()
            failures.append(f"data: {label}: read")
        except ValueError:
            pass
        except Exception as error:
            failures.append(f"data: {label}: raised {type(error).__name__}, not ValueError")
        if label == "built by a call":
            result = subprocess.run([sys.executable, "-I", str(copied), str(PLANS / "create.json"),
                                     str(scratch / "no-answer.json"), COMMIT], capture_output=True, text=True)
            check(result.returncode == 1 and result.stdout.splitlines()
                  == ["refused: settings.py: cannot be read as data: ValueError"],
                  f"data: {label}: exit {result.returncode}: {result.stdout}{result.stderr}")
    check(not marker.exists(), "data: settings.py's code ran")

for failure in failures:
    print(f"FAIL: {failure}", file=sys.stderr)
if failures:
    sys.exit(1)
print("azure-apply-guard: every case holds")
