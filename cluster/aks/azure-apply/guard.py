#!/usr/bin/env python3
"""Decide whether a plan of infra/azure may be applied unattended.

    terraform show -json <planfile> > plan.json
    python3 guard.py plan.json <approvals answer> <commit>

Exit 0 when the plan may be applied, 1 when it may not or is not given those
three arguments. It prints first what chuggy approved, or why nothing is. A
refusal refuses the whole plan, and every refusal is printed, one line each,
naming the change's address, its actions and the rule that refused it; a plan
allowed prints each Delete and Replace it allows as approved. NO LINE CARRIES
A `before` OR `after` VALUE: a plan holds secrets, and the run's log is not
where they go.

The whole plan is refused when it is not a JSON object, has `errored` true or
`complete` false, holds anything in `action_invocations`,
`deferred_action_invocations` or `deferred_changes`, any resource change has a
`module_address`, or an output that cluster/aks/settings.py reads is missing
from `planned_values.outputs`. An action is a provider's own operation, such as
stopping a machine, which Terraform runs beside a create or an update and lists
in no resource change. settings.py is read as data and never run, because it is
among what a run applies (settings_outputs), and one that cannot be read so
refuses the plan.

Each managed resource change is then decided by the first rule that fits it:

  - PROTECTED, what the run itself stands on, by the change's type and name
    whatever its instance key, or a change moved from one of them: only an
    unmoved `no-op`. No approval lifts this.
  - BY_HAND, what the applier's identity holds no right to write: the same.
  - `no-op`, `create` or `update`: allowed.
  - any action set holding `delete` (a delete, a replace in either order, a
    deposed object): allowed only where its address and its effect, `Delete`
    or `Replace`, are approved together.
  - anything else, `forget` and an action this does not know among them:
    refused.

Data sources are not changes and are ignored. An `ephemeral` resource is
nowhere in a plan's JSON, so plan.sh refuses one before it plans.
tests/azure-apply-guard.py pins both lists and every rule.

WHAT IS APPROVED is what chuggy answered approvals.py, kept in the answer
file: for the run's commit, each Delete and Replace subject an Admin approved
in the tickets that commit brought in, as (subject, effect) pairs. Every
uncertainty approves nothing: no answer, one that is not JSON or not exactly
chuggy's shape, one of another commit, or a run's commit that is not a full
lowercase hash. `complete` false still approves what is listed: chuggy sets it
where it weighed fewer tickets than landed, or left a ticket's items out for
room, and what it leaves out is only ever not approved, so an incomplete
answer withholds approvals and never grants one. It is false on every answer
once more tickets have landed than chuggy weighs, so refusing it would approve
nothing ever.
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

OUTSIDE_CHANGES = ("action_invocations", "deferred_action_invocations", "deferred_changes")

ALLOWED = (["no-op"], ["create"], ["update"])

COMMIT = re.compile(r"[0-9a-f]{40}")
ANSWER_KEYS = frozenset({"commit", "approved", "excluded", "complete"})
APPROVED_MAX = 512
EXCLUDED_MAX = 64
WHY = frozenset({"AncestryUnknown", "SummaryUnavailable", "SummaryUnreadable", "ApprovalUntied"})
APPROVED_EFFECTS = frozenset({"Delete", "Replace"})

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


def _ticket(value):
    return type(value) is int and 0 < value <= 2**53 - 1


def approved_of(text, commit):
    """(frozenset of (subject, effect), None) of chuggy's answer for the run's
    `commit`, or (frozenset(), why) where it approves nothing."""
    nothing = frozenset()
    if not isinstance(commit, str) or not COMMIT.fullmatch(commit):
        return nothing, "the run's commit is not a full lowercase hash"
    if text is None:
        return nothing, "chuggy gave no answer"
    try:
        answer = json.loads(text)
    except (ValueError, RecursionError):
        return nothing, "the answer is not JSON"
    if not isinstance(answer, dict) or answer.keys() != ANSWER_KEYS:
        return nothing, "the answer is not an object of commit, approved, excluded and complete"
    if answer["commit"] != commit:
        return nothing, "the answer is of another commit"
    if type(answer["complete"]) is not bool:
        return nothing, "`complete` is not a boolean"
    excluded = answer["excluded"]
    if not isinstance(excluded, list) or len(excluded) > EXCLUDED_MAX:
        return nothing, f"`excluded` is not a list of at most {EXCLUDED_MAX}"
    for item in excluded:
        if (not isinstance(item, dict) or item.keys() != {"ticket", "why"}
                or not _ticket(item["ticket"])
                or type(item["why"]) is not str or item["why"] not in WHY):
            return nothing, "an exclusion is not a ticket and a known why"
    approved = answer["approved"]
    if not isinstance(approved, list) or len(approved) > APPROVED_MAX:
        return nothing, f"`approved` is not a list of at most {APPROVED_MAX}"
    pairs = set()
    for item in approved:
        if (not isinstance(item, dict) or item.keys() != {"ticket", "subject", "effect"}
                or not _ticket(item["ticket"])
                or type(item["subject"]) is not str or not item["subject"]
                or type(item["effect"]) is not str or item["effect"] not in APPROVED_EFFECTS):
            return nothing, "an approval is not a ticket, a subject and a Delete or a Replace"
        pairs.add((item["subject"], item["effect"]))
    return frozenset(pairs), None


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
        try:
            named = effect(actions)
        except ValueError:
            return "an action set the guard does not allow"
        address = change.get("address")
        if isinstance(address, str) and (address, named) in approved:
            return None
        return f"a {named} that is not approved"
    return "an action set the guard does not allow"


def refusals(plan, outputs, approved=frozenset()):
    """Every refusal of a plan, as (address, actions, rule); empty where it may
    be applied. `outputs` are the output names the plan must carry and
    `approved` the (address, effect) pairs whose Delete or Replace is
    allowed."""
    if not isinstance(plan, dict):
        return [("plan", None, "not a JSON object")]
    found = []
    if plan.get("errored", False) is not False:
        found.append(("plan", None, "`errored` is true"))
    if plan.get("complete", True) is not True:
        found.append(("plan", None, "`complete` is false"))
    for key in OUTSIDE_CHANGES:
        if plan.get(key) not in (None, []):
            found.append(("plan", None, f"`{key}` is not empty"))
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


def _approved_lines(plan):
    """An `allowed:` line for each Delete and Replace of a plan refusals()
    found nothing in, every one of which it allowed as approved."""
    for change in plan.get("resource_changes", []):
        if change.get("mode") != "managed":
            continue
        actions = change["change"]["actions"]
        if "delete" in actions:
            yield f"allowed: {change['address']} {effect(actions)}, approved"


def main(argv):
    if len(argv) != 4:
        print("usage: guard.py <terraform show -json output> <approvals answer> <commit>", file=sys.stderr)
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
    try:
        text = Path(argv[2]).read_text()
    except FileNotFoundError:
        text = None
    except (OSError, ValueError):
        text = ""
    approved, why = approved_of(text, argv[3])
    if why is not None:
        print(f"approved: nothing, because {why}")
    else:
        print(f"approved: {len(approved)} Delete and Replace subjects, by chuggy at {argv[3]}")
    found = refusals(plan, outputs, approved)
    for refusal in found:
        print(_line(*refusal))
    if found:
        return 1
    for line in _approved_lines(plan):
        print(line)
    print("allowed: the plan may be applied")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
