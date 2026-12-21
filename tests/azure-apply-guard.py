#!/usr/bin/env python3
"""The guard that decides whether a merged plan of infra/azure may be applied.

    azure-apply-guard.py <repository root>

Runs cluster/aks/azure-apply/guard.py as the applier will, over the plans in
tests/azure-apply-guard/, written to the shape `terraform show -json` documents,
and calls its `refusals` with an approved set, which the command line always
leaves empty. Every `before` and `after` in a plan here holds a value marked
SECRET-BEFORE-OR-AFTER, and no line the guard prints may carry one.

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


def run(path):
    result = subprocess.run(
        [sys.executable, "-I", str(GUARD), str(path)], capture_output=True, text=True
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
    "delete.json": (1, ["a delete whose address is not approved"]),
    "replace-delete-first.json": (1, ["a delete whose address is not approved"]),
    "replace-create-first.json": (1, ["a delete whose address is not approved"]),
    "deposed.json": (1, ["a delete whose address is not approved"]),
    "forget.json": (1, ["an action set the guard does not allow"]),
    "unknown-action.json": (1, ["an action set the guard does not allow"]),
    "errored.json": (1, ["`errored` is true"]),
    "incomplete.json": (1, ["`complete` is false"]),
    "module.json": (1, ["a resource in a module"]),
    "missing-output.json": (1, ["output `postgres_fqdn` is missing"]),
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

# A delete, either replace and a deposed object pass with their address
# approved, and only with it; forget and an unknown action do not.
for name in ("delete.json", "replace-delete-first.json", "replace-create-first.json", "deposed.json"):
    plan = json.loads((PLANS / name).read_text())
    check(guard.refusals(plan, OUTPUTS, frozenset({RETIRED})) == [], f"{name}: refused when approved")
    check(guard.refusals(plan, OUTPUTS, frozenset({RETIRED + "[0]"})) != [], f"{name}: another address approves it")
for name in ("forget.json", "unknown-action.json"):
    plan = json.loads((PLANS / name).read_text())
    check(guard.refusals(plan, OUTPUTS, frozenset({RETIRED})) != [], f"{name}: allowed when approved")

# Not a JSON object, or not JSON.
with tempfile.TemporaryDirectory() as scratch:
    for name, text in (("list.json", "[]"), ("text.json", "not json"), ("absent.json", None)):
        path = Path(scratch) / name
        if text is not None:
            path.write_text(text)
        code, lines = run(path)
        check(code == 1 and lines and lines[0].startswith("refused: plan: "), f"{name}: {code} {lines}")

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
                approved = frozenset({case["address"], case.get("previous_address", "")})
                for given in (frozenset(), approved):
                    found = guard.refusals(with_changes(case), OUTPUTS, given)
                    check(len(found) == 1 and found[0][2].startswith(f"{rule}:"),
                          f"{case['address']} {case['change']['actions']} from "
                          f"{case.get('previous_address')} approved={bool(given)}: {found}")

# All of them in one plan, run: one line each, and no value printed.
with tempfile.TemporaryDirectory() as scratch:
    path = Path(scratch) / "listed.json"
    path.write_text(json.dumps(with_changes(*every)))
    code, lines = run(path)
    check(code == 1 and len(lines) == len(every), f"listed: exit {code}, {len(lines)} lines of {len(every)}")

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
    result = subprocess.run([sys.executable, "-I", str(copied), str(PLANS / "create.json")],
                            capture_output=True, text=True)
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
            result = subprocess.run([sys.executable, "-I", str(copied), str(PLANS / "create.json")],
                                    capture_output=True, text=True)
            check(result.returncode == 1 and result.stdout.splitlines()
                  == ["refused: settings.py: cannot be read as data: ValueError"],
                  f"data: {label}: exit {result.returncode}: {result.stdout}{result.stderr}")
    check(not marker.exists(), "data: settings.py's code ran")

for failure in failures:
    print(f"FAIL: {failure}", file=sys.stderr)
if failures:
    sys.exit(1)
print("azure-apply-guard: every case holds")
