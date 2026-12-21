#!/usr/bin/env python3
"""Decide whether a plan of infra/azure may be applied unattended.

    terraform show -json <planfile> > plan.json
    python3 guard.py plan.json

Exit 0 when the plan may be applied, 1 when it may not. A refusal refuses the
whole plan, and every refusal is printed, one line each, naming the change's
address, its actions and the rule that refused it. NO LINE CARRIES A `before`
OR `after` VALUE: a plan holds secrets, and the run's log is not where they go.

The whole plan is refused when it is not a JSON object, has `errored` true or
`complete` false, any resource change has a `module_address`, or an output that
cluster/aks/settings.py reads is missing from `planned_values.outputs`. That
file is read as data and never run, because it is among what a run applies
(settings_outputs), and one that cannot be read so refuses the plan.

Each managed resource change is then decided by the first rule that fits it:

  - PROTECTED, what the run itself stands on, by the change's type and name
    whatever its instance key, or a change moved from one of them: only an
    unmoved `no-op`. No approval lifts this.
  - BY_HAND, what the applier's identity holds no right to write: the same.
  - `no-op`, `create` or `update`: allowed.
  - any action set holding `delete` (a delete, a replace in either order, a
    deposed object): allowed only where its address is approved.
  - anything else, `forget` and an action this does not know among them:
    refused.

Data sources are not changes and are ignored. tests/azure-apply-guard.py pins
both lists and every rule.
"""

import ast
import json
import re
import sys
from pathlib import Path

PROTECTED = frozenset({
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
})

BY_HAND = frozenset({
    "azurerm_role_definition.cost_reader",
    "azurerm_role_definition.records_writer",
    "azurerm_role_assignment.spend_check",
    "azurerm_management_lock.delete",
})

ALLOWED = (["no-op"], ["create"], ["update"])

_KEY = r'\[(?:\d+|"(?:[^"\\]|\\.)*")\]'
_NAME = r"[A-Za-z_][A-Za-z0-9_-]*"
_ADDRESS = re.compile(
    rf"(?:module\.{_NAME}(?:{_KEY})?\.)*(?:data\.)?({_NAME})\.({_NAME})(?:{_KEY})?"
)


def effect(actions):
    """The effect chuggy's change summary names for a change's actions, or
    None for a `no-op`. Any other set of actions is a ValueError."""
    if actions == ["no-op"]:
        return None
    if actions == ["create"]:
        return "Create"
    if actions == ["update"]:
        return "Update"
    if actions == ["delete"]:
        return "Delete"
    if actions in (["delete", "create"], ["create", "delete"]):
        return "Replace"
    raise ValueError(f"no effect for actions {actions!r}")


def settings_outputs():
    """The outputs cluster/aks/settings.py renders the cluster's settings from.

    READ AS DATA, NEVER RUN. settings.py is among what a run applies, a file
    the source `fabric-azure` keeps, so running it would let what the guard
    judges decide the guard's verdict. Its one top-level `SETTINGS = {...}` is
    parsed and evaluated as a literal; nothing in the file is imported,
    executed or run. A ValueError where SETTINGS is assigned anything but once,
    or is not a literal dict of str to str."""
    path = Path(__file__).resolve().parent.parent / "settings.py"
    tree = ast.parse(path.read_text(), filename=str(path))
    assigned = [
        node for node in tree.body
        if (isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "SETTINGS" for t in node.targets))
        or (isinstance(node, (ast.AnnAssign, ast.AugAssign))
            and isinstance(node.target, ast.Name) and node.target.id == "SETTINGS")
    ]
    if len(assigned) != 1:
        raise ValueError(f"SETTINGS is assigned {len(assigned)} times, not once")
    node = assigned[0]
    if not isinstance(node, ast.Assign) or len(node.targets) != 1:
        raise ValueError("SETTINGS is not assigned alone")
    settings = ast.literal_eval(node.value)
    if not isinstance(settings, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in settings.items()
    ):
        raise ValueError("SETTINGS is not a dict of str to str")
    return frozenset(settings.values())


def _resource(address):
    """`type.name` of an address, whatever its instance key, or None."""
    if not isinstance(address, str):
        return None
    match = _ADDRESS.fullmatch(address)
    return f"{match[1]}.{match[2]}" if match else None


def _decide(change, actions, approved):
    """The rule refusing one managed change, or None where it is allowed."""
    kind, name = change.get("type"), change.get("name")
    resource = None
    if isinstance(kind, str) and isinstance(name, str):
        resource = _resource(f"{kind}.{name}")
    moved = change.get("previous_address") is not None
    previous = _resource(change.get("previous_address")) if moved else None
    if resource is None or (moved and previous is None):
        return "its address cannot be read"
    for rule, listed in (("PROTECTED", PROTECTED), ("BY_HAND", BY_HAND)):
        if resource in listed or previous in listed:
            if actions == ["no-op"] and not moved:
                return None
            return f"{rule}: only an unmoved no-op is allowed"
    if actions in ALLOWED:
        return None
    if isinstance(actions, list) and "delete" in actions:
        if change.get("address") in approved:
            return None
        return "a delete whose address is not approved"
    return "an action set the guard does not allow"


def refusals(plan, outputs, approved=frozenset()):
    """Every refusal of a plan, as (address, actions, rule); empty where it may
    be applied. `outputs` are the output names the plan must carry and
    `approved` the addresses whose delete is allowed."""
    if not isinstance(plan, dict):
        return [("plan", None, "not a JSON object")]
    found = []
    if plan.get("errored", False) is not False:
        found.append(("plan", None, "`errored` is true"))
    if plan.get("complete", True) is not True:
        found.append(("plan", None, "`complete` is false"))
    planned = plan.get("planned_values")
    carried = planned.get("outputs") if isinstance(planned, dict) else None
    carried = carried if isinstance(carried, dict) else {}
    for output in sorted(outputs - carried.keys()):
        found.append(("plan", None, f"output `{output}` is missing"))
    changes = plan.get("resource_changes", [])
    if not isinstance(changes, list):
        return found + [("plan", None, "`resource_changes` is not a list")]
    for change in changes:
        if not isinstance(change, dict):
            found.append(("plan", None, "a resource change is not an object"))
            continue
        address = change.get("address")
        body = change.get("change")
        actions = body.get("actions") if isinstance(body, dict) else None
        if "module_address" in change:
            found.append((address, actions, "a resource in a module"))
            continue
        if change.get("mode") == "data":
            continue
        if change.get("mode") != "managed":
            found.append((address, actions, "neither a managed resource nor data"))
            continue
        rule = _decide(change, actions, approved)
        if rule is not None:
            found.append((address, actions, rule))
    return found


def _line(address, actions, rule):
    if address == "plan" and actions is None:
        return f"refused: plan: {rule}"
    shown = (
        json.dumps(actions)
        if isinstance(actions, list) and all(isinstance(a, str) for a in actions)
        else "(unreadable actions)"
    )
    where = address if isinstance(address, str) else "(no address)"
    return f"refused: {where} {shown}: {rule}"


def main(argv):
    if len(argv) != 2:
        print("usage: guard.py <terraform show -json output>", file=sys.stderr)
        return 1
    try:
        plan = json.loads(Path(argv[1]).read_text())
    except (OSError, ValueError) as error:
        print(f"refused: plan: cannot be read as JSON: {type(error).__name__}")
        return 1
    try:
        outputs = settings_outputs()
    except Exception as error:
        print(f"refused: settings.py: cannot be read as data: {type(error).__name__}")
        return 1
    found = refusals(plan, outputs, frozenset())
    for refusal in found:
        print(_line(*refusal))
    if found:
        return 1
    print("allowed: the plan may be applied")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
