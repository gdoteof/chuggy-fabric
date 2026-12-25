#!/usr/bin/env python3
"""The plan of a ticket's infra/azure: .chug/tasks/plan-azure.sh, its helper
plan-azure.py and the catalog's `plan-azure`, `approval-azure` and `azure`.

    python3 -I tests/plan-azure.py <repository root>

No Terraform, no network. Each case is named, and a failure prints its name.

THE TREE (`tree:` cases), over copies of this tree's infra/azure as main and
the ticket: each refusal, (a) a `terraform`, `provider`, `data`, `ephemeral`,
`action`, `action_trigger`, `module`, `import` or `check` block changed, added
or removed, some with unquoted labels, some nested, one after a /* */ comment
and one in a subdirectory; (b)
a new call of `file`, a `file*` function, `templatefile` and `nonsensitive`,
one inside a string's interpolation and one through `core::`; (c) each file kind left out, at the
top and below it; and a symbolic link. Their neighbours are planned: a changed
resource, an alert's unlabelled `action` block, a changed production.tfvars, a comment, a second call written as
main's, and a ticket's own lock and backend file, which the built directory
replaces with main's while it leaves every left-out kind out.

THE SUMMARY (`summary:` cases), from a fixture `show -json` holding a create,
an update, a delete, a replace in both orders, deposed objects, a data source
and a no-op, with a value in every `before` and `after`: the changes, their
order and deduplication, both handoffs as written and neither holding a value;
and (d), each refused and its neighbour planned, the address bound in code
points and not bytes. Then Terraform's readable text, `show -no-color`'s: in
plan.md after the list, in a fence a run of backticks in it cannot close, with
no control character surviving but newline and tab, and, past 1,000,000 bytes
of multi-byte lines, cut at a line's end under a line saying so, the list
whole; and absent from a plan changing nothing and from a refusal.

THE CATALOG (`catalog:` cases): `plan-azure`, `approval-azure`, the `azure`
plan's stages in order, its checks `ci-azure`, `approved` the default, and the
output; and `ci-azure` held to `ci` but for its commands, its last running
main's applier-apart.sh in mode `azure`, and no other plan running it.

THE RUN (`run:` cases): the catalog's own command, under `sh -eu`, in a clone
whose `origin main` is a commit of this tree's files, with `curl`, `timeout`
and Terraform (put in place by a `fetch-terraform.py` of that commit) faked.
`sh` is a link to dash first on PATH, as /bin/sh is in the image a job runs
in. The ticket's own plan-azure.sh and applier-apart.sh never run, and with
both changed, init, plan and show still do; a ticket changing guard.py and
infra/azure together is refused by main's applier-apart.sh before Terraform is
called or azure-plan written. Init, plan and show take
the flags the header names, from a directory outside the checkout holding
main's lock, and both shows read the saved plan; Terraform's environment;
the readable plan in plan.md and not printed; the subscription read from a token
exchange that puts no token on a command line; nothing printed holding a
token or a value; the checkout left as it was but for azure-plan; a refusal
minting nothing; and none or two subscriptions, a plan exiting 1, or a
failing `show -no-color`, failing with nothing handed back.

WHAT IT CANNOT SHOW: the real Terraform, Entra ID and ARM, and chuggy's
reading of the catalog beyond its schema.
"""

import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(sys.argv[1]).resolve()
INFRA = ROOT / "infra/azure"
WORK = Path(tempfile.mkdtemp(prefix="plan-azure-"))
MAIN_COMMIT = "a" * 40
TICKET_COMMIT = "b" * 40
SECRET = "ATTRIBUTE-VALUE-SECRET"

failures = []


def check(name, condition, message=""):
    if not condition:
        failures.append(f"{name}: {message}" if message else name)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


helper = load("plan_azure", ROOT / ".chug/tasks/plan-azure.py")
guard = load("guard", ROOT / "cluster/aks/azure-apply/guard.py")


def copy(source, target):
    """source at target, writable, though nix hands this check a read-only tree."""
    if source.is_dir():
        shutil.copytree(source, target, copy_function=shutil.copyfile)
    else:
        shutil.copyfile(source, target)
    for path in [target, *target.rglob("*")]:
        path.chmod(path.stat().st_mode | stat.S_IWUSR | (stat.S_IXUSR if path.is_dir() else 0))


# THE TREE.

def tree(name, change):
    """A ticket tree: main's infra/azure, then `change` applied to it."""
    ticket = WORK / "trees" / name
    copy(INFRA, ticket)
    change(ticket)
    return ticket


def append(relative, text):
    def change(ticket):
        path = ticket / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as out:
            out.write(text)
    return change


def replace(relative, old, new):
    def change(ticket):
        path = ticket / relative
        body = path.read_text()
        assert old in body, f"{relative} does not hold {old!r}"
        path.write_text(body.replace(old, new, 1))
    return change


def write(relative, text="x\n"):
    def change(ticket):
        path = ticket / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return change


REFUSED = {
    # (a)
    "tree: (a) a terraform block changed": replace("versions.tf", '"= 2.14.0"', '"= 2.13.0"'),
    "tree: (a) a terraform block added": append("extra.tf", '\nterraform {\n  required_version = ">= 1.9"\n}\n'),
    "tree: (a) a provider block added": append("extra.tf", '\nprovider "random" {}\n'),
    "tree: (a) a provider block changed": replace("providers.tf", '"core"', '"none"'),
    "tree: (a) a data block added": append("extra.tf", '\ndata "external" "x" {\n  program = ["sh"]\n}\n'),
    "tree: (a) a data block changed": replace(
        "providers.tf", 'data "azurerm_client_config" "current" {}',
        'data "azurerm_client_config" "current" {\n  provider = azurerm\n}'),
    "tree: (a) a data block removed": replace(
        "providers.tf", 'data "azurerm_client_config" "current" {}', ""),
    "tree: (a) a module block added": append("extra.tf", '\nmodule "m" {\n  source = "./m"\n}\n'),
    "tree: (a) a data block with unquoted labels": append(
        "extra.tf", '\ndata external x {\n  program = ["sh"]\n}\n'),
    "tree: (a) a provider block with an unquoted label": append("extra.tf", '\nprovider random {}\n'),
    "tree: (a) a module block with an unquoted label": append("extra.tf", '\nmodule m {\n  source = "./m"\n}\n'),
    "tree: (a) an import block added": append(
        "extra.tf", '\nimport {\n  to = azurerm_resource_group.main\n  id = "x"\n}\n'),
    "tree: (a) a check block added": append("extra.tf", '\ncheck "c" {\n  assert {\n    condition = true\n    error_message = "x"\n  }\n}\n'),
    "tree: (a) a data block nested in a resource": append(
        "extra.tf", '\nresource "terraform_data" "n" {\n  data {\n    x = 1\n  }\n}\n'),
    "tree: (a) a data block after a /* */ comment": append(
        "extra.tf", '\n/* a comment */ data "http" "x" {\n  url = "https://example.invalid"\n}\n'),
    "tree: (a) a data block in a subdirectory": append(
        "nested/extra.tf", '\ndata "http" "x" {\n  url = "https://example.invalid"\n}\n'),
    "tree: (a) an ephemeral block added": append(
        "extra.tf", '\nephemeral "azapi_resource_action" "x" {\n  method = "POST"\n}\n'),
    "tree: (a) an ephemeral block with unquoted labels": append(
        "extra.tf", '\nephemeral azapi_resource_action x {\n  method = "POST"\n}\n'),
    "tree: (a) an action block added": append(
        "extra.tf", '\naction "azapi_resource_action" "x" {\n  config {\n    method = "POST"\n  }\n}\n'),
    "tree: (a) an action block with unquoted labels": append(
        "extra.tf", '\naction azapi_resource_action x {\n  config {\n    method = "POST"\n  }\n}\n'),
    "tree: (a) an action_trigger block added": append(
        "extra.tf", '\nresource "terraform_data" "n" {\n  lifecycle {\n    action_trigger {\n'
        '      events  = [after_create]\n      actions = [action.azapi_resource_action.x]\n    }\n  }\n}\n'),
    # (b)
    "tree: (b) a file call": append("extra.tf", '\nlocals {\n  x = file("/etc/passwd")\n}\n'),
    "tree: (b) a file call of main's file under another name": append(
        "extra.tf", '\nlocals {\n  x = file("${path.module}/registry-pushes.json ")\n}\n'),
    "tree: (b) a filebase64 call": append("extra.tf", '\nlocals {\n  x = filebase64("x")\n}\n'),
    "tree: (b) a fileset call": append("extra.tf", '\nlocals {\n  x = fileset(path.module, "*")\n}\n'),
    "tree: (b) a templatefile call": append("extra.tf", '\nlocals {\n  x = templatefile("x", {})\n}\n'),
    "tree: (b) a nonsensitive call": append(
        "extra.tf", '\noutput "x" {\n  value = nonsensitive(random_password.p.result)\n}\n'),
    "tree: (b) a file call in an interpolation": append(
        "extra.tf", '\nlocals {\n  x = "a-${file("/etc/hostname")}"\n}\n'),
    "tree: (b) a file call through core::": append("extra.tf", '\nlocals {\n  x = core::file("x")\n}\n'),
    "tree: (b) a file call after a comment": append("extra.tf", '\nlocals {\n  x = file /* c */ ("x")\n}\n'),
    # (c)
    "tree: (c) a .terraform directory": write(".terraform/providers/x"),
    "tree: (c) a .terraformrc": write(".terraformrc"),
    "tree: (c) a .terraform lock below the top": write("nested/.terraform.lock.hcl"),
    "tree: (c) a terraform.d": write("terraform.d/plugins/x"),
    "tree: (c) a *.tf.json": write("extra.tf.json", "{}\n"),
    "tree: (c) an override.tf": write("override.tf", "locals {}\n"),
    "tree: (c) an *_override.tf": write("aks_override.tf", "locals {}\n"),
    "tree: (c) an *_override.tf below the top": write("nested/aks_override.tf", "locals {}\n"),
    # What cannot be read.
    "tree: a symbolic link": lambda t: (t / "linked.tf").symlink_to("/etc/passwd"),
    "tree: an unclosed heredoc": append("extra.tf", '\nlocals {\n  x = <<EOT\nnever closed\n}\n'),
}

PLANNED = {
    "tree: a resource changed": replace("storage.tf", "resource ", "# a comment\nresource "),
    "tree: a resource added": append(
        "extra.tf", '\nresource "azurerm_resource_group" "extra" {\n  name     = "x"\n  location = "y"\n}\n'),
    "tree: an alert's action block added": append(
        "extra.tf", '\nresource "azurerm_monitor_metric_alert" "extra" {\n  action {\n'
        '    action_group_id = "x"\n  }\n}\n'),
    "tree: production.tfvars changed": append("environments/production.tfvars", '\n# a comment\n'),
    "tree: a comment inside a data block": replace(
        "providers.tf", 'data "azurerm_client_config" "current" {}',
        'data "azurerm_client_config" "current" {\n  # a comment\n}'),
    "tree: a second call written as main's": append(
        "extra.tf", '\nlocals {\n  again = jsondecode(file("${path.module}/registry-pushes.json"))\n}\n'),
    "tree: a ticket's own lock and backend file": lambda t: (
        (t / ".terraform.lock.hcl").write_text("# the ticket's lock\n"),
        (t / "environments/production.backend.hcl").write_text('key = "elsewhere"\n'),
    ),
}

for name, change in REFUSED.items():
    reasons = helper.refusals(tree(name, change), INFRA)
    check(name, reasons, "was not refused")

for name, change in PLANNED.items():
    ticket = tree(name, change)
    reasons = helper.refusals(ticket, INFRA)
    check(name, not reasons, f"was refused: {reasons}")
    dest = WORK / "built" / name / "infra/azure"
    helper.build(ticket, INFRA, dest)
    for relative in (".terraform.lock.hcl", "environments/production.backend.hcl"):
        check(name, (dest / relative).read_bytes() == (INFRA / relative).read_bytes(),
              f"the built {relative} is not main's")
    built = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
    given = sorted(p.relative_to(ticket).as_posix() for p in ticket.rglob("*") if p.is_file())
    check(name, built == given, f"the built directory holds {built}, not {given}")

name = "tree: the built directory leaves every left-out kind out"
ticket = tree(name, lambda t: None)
kinds = [".terraform/x", ".terraformrc", "nested/.terraform.lock.hcl", "terraform.d/x", "x.tf.json",
         "override.tf", "aks_override.tf", "Upper_Override.TF"]
for relative in kinds:
    write(relative)(ticket)
dest = WORK / "built" / name / "infra/azure"
helper.build(ticket, INFRA, dest)
for relative in kinds:
    check(name, not (dest / relative).exists(), f"{relative} was put in the planned directory")
check(name, (dest / "storage.tf").is_file(), "storage.tf was left out")
for relative in kinds:
    check(f"tree: left_out names {relative}", helper.left_out(relative))
for relative in ("storage.tf", "environments/production.tfvars", "registry-pushes.json", "terraform.tf",
                 "overrides.tf", "x.tf.jsonc"):
    check(f"tree: left_out passes {relative}", not helper.left_out(relative))


# THE SUMMARY.

def resource(address, actions, mode="managed", **extra):
    kind, name = address.split("[")[0].split(".")[-2:]
    return {"address": address, "mode": mode, "type": kind, "name": name.split("[")[0],
            "change": {"actions": actions, "before": {"v": SECRET}, "after": {"v": SECRET}}, **extra}


FIXTURE = {
    "format_version": "1.2",
    "terraform_version": "1.17.2",
    "variables": {"postgres_password": {"value": SECRET}},
    "resource_changes": [
        resource("azurerm_a.create", ["create"]),
        resource("azurerm_a.update", ["update"]),
        resource("azurerm_a.delete", ["delete"]),
        resource('azurerm_a.replace["one"]', ["delete", "create"]),
        resource("azurerm_a.replace_first", ["create", "delete"]),
        resource("azurerm_a.deposed", ["delete"], deposed="00000001"),
        resource("azurerm_a.deposed", ["delete"], deposed="00000002"),
        resource("data.azurerm_b.read", ["read"], mode="data"),
        resource("azurerm_a.unchanged", ["no-op"]),
    ],
}
READABLE = (
    "Terraform will perform the following actions:\n\n"
    "  # azurerm_a.update will be updated in-place\n"
    '  ~ resource "azurerm_a" "update" {\n'
    "      ~ v = (sensitive value)\n"
    "    }\n\n"
    "Plan: 2 to add, 1 to change, 4 to destroy.\n"
)
EXPECTED = [
    ("azurerm_a.create", "Create"),
    ("azurerm_a.update", "Update"),
    ("azurerm_a.delete", "Delete"),
    ('azurerm_a.replace["one"]', "Replace"),
    ("azurerm_a.replace_first", "Replace"),
    ("azurerm_a.deposed", "Delete"),
]

name = "summary: the fixture's changes"
check(name, helper.summary(FIXTURE, guard.effect) == EXPECTED, f"{helper.summary(FIXTURE, guard.effect)}")

name = "summary: the handoffs as written"
plan_json = WORK / "plan.json"
plan_json.write_text(json.dumps(FIXTURE))
plan_text = WORK / "plan.txt"
plan_text.write_text(READABLE)
handoff = WORK / "handoff-plan"


def summarize(handoff, text=None):
    if text is not None:
        plan_text.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
    return helper.main(["plan-azure.py", "summarize", str(plan_json), str(handoff), MAIN_COMMIT, TICKET_COMMIT,
                        str(plan_text)])


status = summarize(handoff)
check(name, status == 0, f"exit {status}")
changes = json.loads((handoff / "changes.json").read_text())
check(name, changes == {"version": 1, "changes": [{"subject": s, "effect": e} for s, e in EXPECTED]},
      f"changes.json: {changes}")
document = (handoff / "plan.md").read_text()
for needle in (MAIN_COMMIT, TICKET_COMMIT, "Terraform 1.17.2"):
    check(name, needle in document, f"plan.md does not name {needle}")
for address, effect in EXPECTED:
    check(name, any(line.split() == [effect, address] for line in document.splitlines()),
          f"plan.md does not list {effect} {address}")
for absent in ("azurerm_a.unchanged", "data.azurerm_b.read"):
    check(name, absent not in document, f"plan.md lists {absent}")
for path in handoff.iterdir():
    check(name, SECRET not in path.read_text(), f"{path.name} holds an attribute value")
    check(name, path.is_file() and not path.is_symlink(), f"{path.name} is not a regular file")


def readable(document):
    """(the lines above Terraform's text, its fence, the lines inside it, the
    lines after it), or None where the document carries no such block."""
    lines = document.split("\n")
    if "## Terraform's plan" not in lines:
        return None
    heading = lines.index("## Terraform's plan")
    opening = next(i for i in range(heading, len(lines)) if lines[i].startswith("```"))
    fence = lines[opening]
    closing = lines.index(fence, opening + 1)
    return lines[:opening], fence, lines[opening + 1:closing], lines[closing + 1:]


name = "summary: Terraform's plan follows the list"
block = readable(document)
check(name, block is not None, "plan.md carries no Terraform plan")
if block is not None:
    above, fence, inside, after = block
    check(name, inside == READABLE.removesuffix("\n").split("\n"), f"inside its fence: {inside}")
    check(name, after == [""], f"after its fence: {after}")
    listed = [i for i, line in enumerate(above) if line.split()[1:] == [EXPECTED[-1][0]]]
    check(name, listed and listed[0] < above.index("## Terraform's plan"), "the list is not first")
    check(name, not any("cut" in line for line in above), "says a text within the bound was cut")

name = "summary: a run of backticks stays inside its fence"
handoff = WORK / "handoff-backticks"
ticks = 'name = "``````"\n````\n```\nafter the backticks\n'
status = summarize(handoff, ticks)
block = readable((handoff / "plan.md").read_text()) if status == 0 else None
check(name, block is not None and block[2] == ticks.removesuffix("\n").split("\n") and len(block[1]) > 6,
      f"exit {status}: {block}")

name = "summary: no control character survives but newline and tab"
handoff = WORK / "handoff-escape"
status = summarize(handoff, "a \x1b[31mred\x1b[0m\x07 line\r\n\tindented \x9b2J\x7f\n")
written = (handoff / "plan.md").read_text() if status == 0 else ""
check(name, status == 0 and "\tindented" in written and "red" in written, f"exit {status}")
check(name, not any(c in written for c in "\x1b\x07\r\x9b\x7f"), "a control character survives")

name = "summary: a text past the bound is cut at a line's end"
handoff = WORK / "handoff-long"
long_lines = [f"{i:06} " + "é€" * 40 for i in range(9000)]  # 200 bytes, 87 code points each
status = summarize(handoff, "\n".join(long_lines) + "\n")
raw = (handoff / "plan.md").read_bytes() if status == 0 else b""
block = readable(raw.decode("utf-8")) if raw else None
check(name, status == 0 and block is not None, f"exit {status}")
check(name, len(raw) <= helper.DOCUMENT_MAX, f"plan.md is {len(raw):,} bytes")
check(name, len(raw) > helper.DOCUMENT_MAX - 200, f"plan.md is {len(raw):,} bytes, cut short of a line's room")
if block is not None:
    above, fence, inside, after = block
    check(name, 0 < len(inside) < len(long_lines) and inside == long_lines[:len(inside)],
          f"{len(inside)} lines kept, or not whole")
    check(name, any("cut" in line and "log" in line for line in above[above.index("## Terraform's plan"):]),
          "no line above the block says it was cut and the log holds it")
    check(name, all(any(line.split() == [e, a] for line in above) for a, e in EXPECTED), "the list was cut")

name = "summary: a plan changing nothing"
handoff = WORK / "handoff-empty"
plan_json.write_text(json.dumps(dict(FIXTURE, resource_changes=[resource("azurerm_a.x", ["no-op"])])))
status = summarize(handoff, READABLE)
check(name, status == 0 and json.loads((handoff / "changes.json").read_text()) == {"version": 1, "changes": []},
      f"exit {status}")
check(name, status == 0 and (handoff / "plan.md").read_text()
      == helper.plan_document([], MAIN_COMMIT, TICKET_COMMIT, "1.17.2", "")
      and "sensitive value" not in (handoff / "plan.md").read_text(), "plan.md is not as it was")

D_REFUSED = {
    "summary: (d) forget": [resource("azurerm_a.x", ["forget"])],
    "summary: (d) read of a managed resource": [resource("azurerm_a.x", ["read"])],
    "summary: (d) an address of 513 code points": [resource("azurerm_a." + "x" * 503, ["create"])],
    "summary: (d) a non-ASCII address of 513 code points": [resource('azurerm_a.x["' + "é" * 498 + '"]', ["create"])],
    "summary: (d) an address holding a newline": [resource('azurerm_a.x["a\\nb"]', ["create"]) | {
        "address": 'azurerm_a.x["a\nb"]'}],
    "summary: (d) an address holding DEL": [resource("azurerm_a.x", ["create"]) | {"address": 'azurerm_a.x["\x7f"]'}],
    "summary: (d) an address holding a C1 control": [resource("azurerm_a.x", ["create"]) | {
        "address": 'azurerm_a.x["\x85"]'}],
    "summary: (d) 1,025 changes": [resource(f"azurerm_a.x{i}", ["create"]) for i in range(1025)],
}
D_PLANNED = {
    "summary: (d) an address of 512 code points": [resource("azurerm_a." + "x" * 502, ["create"])],
    "summary: (d) a non-ASCII address of 512 code points, 1,009 bytes": [
        resource('azurerm_a.x["' + "é" * 497 + '"]', ["create"])],
    "summary: (d) 1,024 changes, and duplicates beyond them": (
        [resource(f"azurerm_a.x{i}", ["create"]) for i in range(1024)] + [resource("azurerm_a.x0", ["create"])]),
}
for name, changes in D_REFUSED.items():
    handoff = WORK / "handoff" / name
    handoff.parent.mkdir(exist_ok=True)
    plan_json.write_text(json.dumps(dict(FIXTURE, resource_changes=changes)))
    status = summarize(handoff, READABLE)
    check(name, status == 3, f"exit {status}")
    if status == 3:
        written = json.loads((handoff / "changes.json").read_text())
        check(name, written == {"version": 1, "changes": [{"subject": "infra/azure", "effect": "Replace"}]},
              f"changes.json: {written}")
        refusal = (handoff / "plan.md").read_text()
        check(name, "No plan was made" in refusal and MAIN_COMMIT in refusal and TICKET_COMMIT in refusal,
              "plan.md does not say why")
        check(name, "x" * 500 not in refusal and "\x7f" not in refusal, "plan.md names the address")
        check(name, "sensitive value" not in refusal, "a refusal carries Terraform's plan")
for key in ("action_invocations", "deferred_action_invocations", "deferred_changes"):
    name = f"summary: (d) {key}"
    for held in ([{"address": "action.azurerm_a.x", "config_values": {"v": SECRET}}], {"0": SECRET}, SECRET):
        try:
            helper.summary(dict(FIXTURE, **{key: held}), guard.effect)
            check(name, False, f"planned with {type(held).__name__}")
        except helper.Refused as refused:
            check(name, SECRET not in str(refused), "the refusal holds a value")
    for held in ([], None):
        check(name, helper.summary(dict(FIXTURE, **{key: held}), guard.effect) == EXPECTED, f"refused {held}")
for name, changes in D_PLANNED.items():
    try:
        helper.summary(dict(FIXTURE, resource_changes=changes), guard.effect)
    except helper.Refused as refused:
        check(name, False, f"was refused: {refused}")

name = "summary: a refusal of the tree, written"
handoff = WORK / "handoff-tree"
ticket = tree(name, REFUSED["tree: (a) a data block added"])
status = helper.main(["plan-azure.py", "prepare", str(ticket), str(INFRA), str(WORK / "unbuilt"), str(handoff),
                      MAIN_COMMIT, TICKET_COMMIT])
check(name, status == 3 and not (WORK / "unbuilt").exists(), f"exit {status}")
if status == 3:
    check(name, json.loads((handoff / "changes.json").read_text())["changes"] == [
        {"subject": "infra/azure", "effect": "Replace"}], "changes.json is not one Replace of infra/azure")
    check(name, "`data`" in (handoff / "plan.md").read_text(), "plan.md does not say a data block differs")

name = "summary: the subscription list"
check(name, helper.subscription({"value": [{"subscriptionId": "33333333-3333-3333-3333-333333333333"}]})
      == "33333333-3333-3333-3333-333333333333")
for listing in ({"value": []}, {"value": [{"subscriptionId": "3" * 36}]},
                {"value": [{"subscriptionId": "33333333-3333-3333-3333-333333333333"}] * 2},
                {"value": [{"subscriptionId": "33333333-3333-3333-3333-333333333333"}], "nextLink": "x"}):
    try:
        helper.subscription(listing)
        check(name, False, f"took {listing}")
    except helper.Refused:
        pass


# THE CATALOG.

catalog = json.loads((ROOT / ".chug/configurations/chuggy-fabric.json").read_text())["configuration"]
workloads = catalog["workloads"]

name = "catalog: plan-azure"
plan_azure = workloads.get("plan-azure", {})
check(name, plan_azure.get("runner") == "Commands", "is not Commands")
check(name, plan_azure.get("route") == "Pool", "is not routed to the Pool")
check(name, plan_azure.get("authority") == {
    "credentials": ["chuggy.connector.azure"], "network": True, "filesystem": "WriteWorkspace"},
    f"authority: {plan_azure.get('authority')}")
check(name, plan_azure.get("handoffs") == ["azure-plan/plan.md", "azure-plan/changes.json"],
      f"handoffs: {plan_azure.get('handoffs')}")
check(name, plan_azure.get("reevaluate", "Always") != "OnChange", "is OnChange")
check(name, "executionRequirement" not in plan_azure and "image" not in plan_azure,
      "names an execution requirement or an image")
commands = plan_azure.get("commands", [])
check(name, len(commands) == 1 and "origin main" in commands[0] and "git archive" in commands[0],
      f"commands: {commands}")

name = "catalog: approval-azure"
approval = workloads.get("approval-azure", {})
check(name, approval.get("runner") == "Approval" and approval.get("approvers") == "Admin",
      f"runner or approvers: {approval}")
check(name, approval.get("shows") == {
    "evaluator": "plan-azure", "document": "azure-plan/plan.md", "changes": "azure-plan/changes.json"},
    f"shows: {approval.get('shows')}")
check(name, approval.get("destructive") == {"approvers": "Admin"}, f"destructive: {approval.get('destructive')}")
check(name, isinstance(approval.get("instructions"), str) and approval["instructions"].strip(), "no instructions")

name = "catalog: the azure plan"
check(name, catalog["plans"].get("azure") == [
    {"name": "checks", "evaluators": ["ci-azure"]},
    {"name": "review", "evaluators": ["review"]},
    {"name": "plan", "evaluators": ["plan-azure"]},
    {"name": "approval", "evaluators": ["approval-azure"]},
], f"azure: {catalog['plans'].get('azure')}")
check(name, catalog["defaults"]["evaluation"] == "approved", "approved is not the default")
check(name, {"name": "Azure plan", "path": "azure-plan/plan.md", "renderer": "Markdown",
             "mediaType": "text/markdown"} in catalog.get("outputs", []), f"outputs: {catalog.get('outputs')}")

name = "catalog: ci-azure"
ci, ci_azure = workloads.get("ci", {}), workloads.get("ci-azure", {})
check(name, {k: v for k, v in ci_azure.items() if k != "commands"}
      == {k: v for k, v in ci.items() if k != "commands"} and ci_azure, "is not ci but for its commands")
azure_commands = ci_azure.get("commands", [])
check(name, azure_commands and azure_commands[-1].endswith('applier-apart.sh" azure "$main"')
      and "origin main" in azure_commands[-1] and "git archive" in azure_commands[-1],
      f"commands: {azure_commands}")
check(name, [p for p, stages in catalog["plans"].items()
             if any("ci-azure" in s.get("evaluators", []) for s in stages)] == ["azure"],
      "a plan but azure runs ci-azure")


# THE RUN.

TOKEN = "FEDERATED-TOKEN-VALUE"
ARM_TOKEN = "ARM-ACCESS-TOKEN-VALUE"
SUBSCRIPTION = "33333333-3333-3333-3333-333333333333"
SHELL = shutil.which("dash") or "sh"
FAKES = WORK / "fakes"
FAKES.mkdir()
(FAKES / "sh").symlink_to(SHELL)
LOG = WORK / "calls.jsonl"
CONFIG = WORK / "config.json"

TERRAFORM = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
config = json.loads(Path({str(CONFIG)!r}).read_text())
here = Path.cwd()
entry = {{"program": "terraform", "argv": sys.argv[1:], "env": dict(os.environ), "cwd": str(here),
          "under_timeout": "FAKE_TIMEOUT" in os.environ}}
if sys.argv[1] == "init":
    entry["files"] = sorted(p.relative_to(here).as_posix() for p in here.rglob("*") if p.is_file())
    entry["lock"] = (here / ".terraform.lock.hcl").read_text()
with open({str(LOG)!r}, "a") as log:
    log.write(json.dumps(entry) + "\\n")
readable = sys.argv[1] == "show" and "-no-color" in sys.argv
status = config.get("show -no-color" if readable else sys.argv[1], 0)
if sys.argv[1] == "plan" and status in (0, 2):
    Path([a for a in sys.argv if a.startswith("-out=")][0][5:]).write_text("a saved plan\\n")
if sys.argv[1] == "show" and status == 0:
    print(Path(config["show_text_file" if readable else "show_file"]).read_text(), end="")
sys.exit(status)
"""

TIMEOUT = f"""#!{sys.executable}
import json, os, subprocess, sys
with open({str(LOG)!r}, "a") as log:
    log.write(json.dumps({{"program": "timeout", "argv": sys.argv[1:]}}) + "\\n")
arguments = sys.argv[1:]
while arguments and arguments[0].startswith("-"):
    arguments.pop(0)
sys.exit(subprocess.call(arguments[1:], env=dict(os.environ, FAKE_TIMEOUT="1")))
"""

CURL = f"""#!{sys.executable}
import json, sys
from pathlib import Path
config = json.loads(Path({str(CONFIG)!r}).read_text())
argv = sys.argv[1:]
def after(flag):
    return argv[argv.index(flag) + 1] if flag in argv else None
url = argv[-1]
entry = {{"program": "curl", "argv": argv}}
if url.endswith("/oauth2/v2.0/token"):
    body = Path(after("--data-binary")[1:]).read_text()
    entry["assertion"] = "client_assertion={TOKEN}" in body and "client_id=" in body
    Path(after("--output")).write_text(json.dumps({{"access_token": "{ARM_TOKEN}", "token_type": "Bearer"}}))
else:
    entry["bearer"] = Path(after("--header")[1:]).read_text().strip() == "Authorization: Bearer {ARM_TOKEN}"
    Path(after("--output")).write_text(json.dumps(
        {{"value": [{{"subscriptionId": "{SUBSCRIPTION}"}}] * config.get("subscriptions", 1)}}))
with open({str(LOG)!r}, "a") as log:
    log.write(json.dumps(entry) + "\\n")
"""

FETCH = f"""import os, shutil
from pathlib import Path
shutil.copy(os.environ["FAKE_TERRAFORM"], Path(os.environ["TOOLS_DIR"]) / "terraform")
"""


def executable(path, text):
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


executable(FAKES / "timeout", TIMEOUT)
executable(FAKES / "curl", CURL)
executable(WORK / "terraform", TERRAFORM)
SHOW = WORK / "show.json"
SHOW.write_text(json.dumps(FIXTURE))
SHOW_TEXT = WORK / "show.txt"
SHOW_TEXT.write_text(READABLE)

GIT_ENV = {
    "HOME": str(WORK / "home"), "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "PATH": os.environ["PATH"],
}
(WORK / "home").mkdir()
TMP = WORK / "tmp"
TMP.mkdir()


def git(where, *arguments):
    return subprocess.run(["git", "-C", str(where), *arguments], env=GIT_ENV, check=True,
                          capture_output=True, text=True).stdout.strip()


ORIGIN = WORK / "origin"
for relative in ("infra/azure", ".chug/tasks/plan-azure.sh", ".chug/tasks/plan-azure.py",
                 ".chug/tasks/applier-apart.sh",
                 ".chug/configurations/chuggy-fabric.json",
                 "cluster/aks/azure-apply/guard.py", "cluster/aks/azure-apply/environment.sh"):
    source, target = ROOT / relative, ORIGIN / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    copy(source, target)
(ORIGIN / "cluster/aks/azure-apply/fetch-terraform.py").write_text(FETCH)
subprocess.run(["git", "init", "-q", "-b", "main", str(ORIGIN)], env=GIT_ENV, check=True)
git(ORIGIN, "add", "-A")
git(ORIGIN, "commit", "-q", "-m", "main")
MAIN = git(ORIGIN, "rev-parse", "HEAD")
COMMAND = commands[0] if commands else "false"


STUB = "echo \"the ticket's script ran\"\nexit 0\n"


def clone(name, *changes, stubs=(), touch=()):
    """A checkout of a ticket on main: each change applied to its infra/azure,
    each of `stubs` under .chug/tasks replaced by a script that must never run,
    and each of `touch` given a line."""
    checkout = WORK / "checkouts" / name
    subprocess.run(["git", "clone", "-q", str(ORIGIN), str(checkout)], env=GIT_ENV, check=True)
    git(checkout, "checkout", "-q", "-b", "ticket")
    for change in changes:
        change(checkout / "infra/azure")
    for stub in stubs:
        (checkout / ".chug/tasks" / stub).write_text(STUB)
    for relative in touch:
        with open(checkout / relative, "a") as file:
            file.write("# the ticket's\n")
    git(checkout, "add", "-A", "--force")
    git(checkout, "commit", "-q", "--allow-empty", "-m", "ticket")
    return checkout


def run(checkout, **config):
    CONFIG.write_text(json.dumps(dict({"plan": 2, "show_file": str(SHOW), "show_text_file": str(SHOW_TEXT)},
                                      **config)))
    LOG.write_text("")
    token = WORK / "token"
    token.write_text(TOKEN + "\n")
    env = dict(GIT_ENV, PATH=f"{FAKES}:{os.environ['PATH']}", FAKE_TERRAFORM=str(WORK / "terraform"), TMPDIR=str(TMP),
               AZURE_CLIENT_ID="11111111-1111-1111-1111-111111111111",
               AZURE_TENANT_ID="22222222-2222-2222-2222-222222222222",
               AZURE_FEDERATED_TOKEN_FILE=str(token), AZURE_AUTHORITY_HOST="https://login.example.invalid/")
    result = subprocess.run([SHELL, "-eu", "-c", COMMAND], cwd=checkout, env=env, capture_output=True, text=True)
    calls = [json.loads(line) for line in LOG.read_text().splitlines()]
    return result.returncode, result.stdout + result.stderr, calls


def handed(checkout, name):
    """A handoff's text, or None where none was written."""
    path = checkout / "azure-plan" / name
    return path.read_text() if path.is_file() else None


def summary_of(checkout):
    text = handed(checkout, "changes.json")
    return json.loads(text)["changes"] if text is not None else None


def terraform(calls):
    return [c for c in calls if c["program"] == "terraform"]


name = "run: a plan"
checkout = clone(name, PLANNED["tree: a ticket's own lock and backend file"], PLANNED["tree: a resource changed"])
status, printed, calls = run(checkout)
check(name, status == 0, f"exit {status}: {printed}")
check(name, [c["argv"][0] for c in terraform(calls)] == ["init", "plan", "show", "show"],
      f"terraform ran {[c['argv'] for c in terraform(calls)]}")
if [c["argv"][0] for c in terraform(calls)] == ["init", "plan", "show", "show"]:
    init, plan, show, show_text = terraform(calls)
    check(name, init["argv"] == ["init", "-input=false", "-lockfile=readonly",
                                 "-backend-config=environments/production.backend.hcl"], f"init: {init['argv']}")
    out = [a for a in plan["argv"] if a.startswith("-out=")]
    check(name, plan["argv"][:6] == ["plan", "-input=false", "-refresh=false", "-lock=false", "-detailed-exitcode",
                                     "-var-file=environments/production.tfvars"] and len(plan["argv"]) == 7
          and len(out) == 1, f"plan: {plan['argv']}")
    check(name, plan["under_timeout"] and not any(c["under_timeout"] for c in (init, show, show_text)),
          "only the plan runs beneath timeout")
    check(name, show["argv"][:2] == ["show", "-json"] and show["argv"][2:] == [out[0][5:]] if out else False,
          f"show: {show['argv']}")
    check(name, show_text["argv"] == ["show", "-no-color", out[0][5:]] if out else False,
          f"show: {show_text['argv']}")
    for call in (init, plan, show, show_text):
        where = call["cwd"]
        check(name, not where.startswith(str(checkout)) and where.endswith("/infra/azure"),
              f"terraform {call['argv'][0]} ran in {where}")
        check(name, not out or not out[0][5:].startswith(str(checkout)), "the plan file is in the checkout")
        env = call["env"]
        for key, value in (("ARM_USE_OIDC", "true"), ("ARM_OIDC_TOKEN_FILE_PATH", str(WORK / "token")),
                           ("ARM_CLIENT_ID", "11111111-1111-1111-1111-111111111111"),
                           ("ARM_TENANT_ID", "22222222-2222-2222-2222-222222222222"),
                           ("ARM_SUBSCRIPTION_ID", SUBSCRIPTION), ("ARM_USE_CLI", "false")):
            check(name, env.get(key) == value, f"terraform {call['argv'][0]}: {key} is {env.get(key)!r}")
        check(name, "ARM_USE_AKS_WORKLOAD_IDENTITY" not in env, "ARM_USE_AKS_WORKLOAD_IDENTITY is set")
        check(name, TOKEN not in json.dumps(env) and ARM_TOKEN not in json.dumps(env),
              "a token's value is in Terraform's environment")
    check(name, init["lock"] == (INFRA / ".terraform.lock.hcl").read_text(), "the lock planned is not main's")
    check(name, "storage.tf" in init["files"] and not any(
        helper.left_out(f) for f in init["files"] if f != ".terraform.lock.hcl"),
        f"the planned directory: {init['files']}")
timeouts = [c for c in calls if c["program"] == "timeout"]
check(name, len(timeouts) == 1 and timeouts[0]["argv"][:4] == ["--foreground", "--signal=INT", "--kill-after=5m", "30m"],
      f"timeout: {timeouts}")
curls = [c for c in calls if c["program"] == "curl"]
check(name, len(curls) == 2 and curls[0].get("assertion") and curls[1].get("bearer"), f"curl: {curls}")
check(name, curls and curls[0]["argv"][-1] ==
      "https://login.example.invalid/22222222-2222-2222-2222-222222222222/oauth2/v2.0/token", "the token URL")
check(name, not any(TOKEN in a or ARM_TOKEN in a for c in curls for a in c["argv"]),
      "a token is on curl's command line")
for value in (TOKEN, ARM_TOKEN, SECRET):
    check(name, value not in printed, f"{value} was printed")
check(name, summary_of(checkout) == [{"subject": s, "effect": e} for s, e in EXPECTED], "changes.json")
document = handed(checkout, "plan.md") or ""
check(name, MAIN in document and git(checkout, "rev-parse", "HEAD") in document, "plan.md's commits")
block = readable(document)
check(name, block is not None and block[2] == READABLE.removesuffix("\n").split("\n")
      and all(any(line.split() == [e, a] for line in block[0]) for a, e in EXPECTED),
      "plan.md does not carry Terraform's plan after the list")
check(name, READABLE not in printed and "Terraform will perform" not in printed,
      "Terraform's readable plan was printed a second time")
check(name, not any(SECRET in (handed(checkout, h) or "") for h in ("plan.md", "changes.json")),
      "a handoff holds the JSON plan's secret")
check(name, git(checkout, "status", "--porcelain", "--ignored") == "?? azure-plan/",
      f"the checkout: {git(checkout, 'status', '--porcelain', '--ignored')}")

name = "run: a stale azure-plan is replaced"
(checkout / "azure-plan").mkdir(exist_ok=True)
(checkout / "azure-plan/plan.md").write_text("stale\n")
(checkout / "azure-plan/extra").write_text("stale\n")
status, printed, calls = run(checkout, plan=0)
check(name, status == 0 and sorted(p.name for p in (checkout / "azure-plan").iterdir()) == ["changes.json", "plan.md"]
      and "stale" not in (handed(checkout, "plan.md") or "stale"), f"exit {status}: {printed}")

name = "run: the ticket's own scripts never run"
checkout = clone(name, stubs=("plan-azure.sh", "applier-apart.sh"))
status, printed, calls = run(checkout)
check(name, status == 0, f"exit {status}: {printed}")
check(name, "the ticket's script ran" not in printed, "the ticket's plan-azure.sh or applier-apart.sh ran")
check(name, "applier-apart: clean on mode azure" in printed, f"main's applier-apart.sh did not run: {printed}")
check(name, [c["argv"][0] for c in terraform(calls)] == ["init", "plan", "show", "show"],
      f"terraform ran {[c['argv'] for c in terraform(calls)]}")

name = "run: the guard and infra/azure together"
checkout = clone(name, PLANNED["tree: a resource changed"], touch=("cluster/aks/azure-apply/guard.py",))
status, printed, calls = run(checkout)
check(name, status != 0, f"exit {status}")
check(name, "applier-apart: this change touches both" in printed, f"printed: {printed}")
check(name, not terraform(calls) and not calls, f"it ran {[c['program'] for c in calls]}")
check(name, not (checkout / "azure-plan").exists(), "azure-plan was written")

for name, change in (("run: a refused tree", REFUSED["tree: (a) a data block added"]),
                     ("run: a committed .terraform", REFUSED["tree: (c) a .terraform directory"])):
    checkout = clone(name, change)
    status, printed, calls = run(checkout)
    check(name, status == 0, f"exit {status}: {printed}")
    check(name, not calls, f"it ran {[c['program'] for c in calls]}")
    check(name, summary_of(checkout) == [{"subject": "infra/azure", "effect": "Replace"}],
          "changes.json is not one Replace")

name = "run: a failing show -no-color"
checkout = clone(name)
status, printed, calls = run(checkout, **{"show -no-color": 1})
check(name, status != 0, f"exit {status}")
check(name, [c["argv"][:2] for c in terraform(calls)][-1:] == [["show", "-no-color"]],
      f"terraform ran {[c['argv'] for c in terraform(calls)]}")
check(name, not (checkout / "azure-plan").exists(), "azure-plan was handed back")

for name, config in (("run: no subscription", {"subscriptions": 0}), ("run: two subscriptions", {"subscriptions": 2}),
                     ("run: a plan exiting 1", {"plan": 1})):
    checkout = clone(name)
    status, printed, calls = run(checkout, **config)
    check(name, status != 0, f"exit {status}")
    check(name, "show" not in [c["argv"][0] for c in terraform(calls)], "a plan was shown")
    check(name, not (checkout / "azure-plan/changes.json").exists(), "a change summary was handed back")
    if "subscriptions" in config:
        check(name, not terraform(calls), "terraform ran")

if not os.environ.get("PLAN_AZURE_KEEP"):
    shutil.rmtree(WORK, ignore_errors=True)
for failure in failures:
    print(f"plan-azure: {failure}", file=sys.stderr)
if failures:
    sys.exit(1)
print("plan-azure: the plan of a ticket's infra/azure holds its rules")
