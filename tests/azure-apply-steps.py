#!/usr/bin/env python3
"""The applier's step scripts under cluster/aks/azure-apply, run.

    azure-apply-steps.py <repository root> <dash> <busybox sh> <work directory>

WHAT IS RUN. plan.sh, apply.sh and render.sh run under dash, which is `sh` in
the Debian image their step runs in, and settings.sh under BusyBox's, which is
the Alpine image's; each from where the tree puts it, so environment.sh and
cluster/aks/settings.py are found where the steps find them. `terraform`,
`timeout` and `kubectl` are this check's own, written with this Python as their
interpreter. The fake `terraform` sits in $TOOLS_DIR, and the scripts reach it
only by putting that first on PATH. Each fake records its arguments, its
environment and its working directory, and exits as a case asks. The fake
`timeout` marks the environment, so a `terraform` beneath it records that it
ran there, and runs the rest of its arguments; it returns their status, or the
case's, as a real one returns 124 at its bound. `terraform output -json`
answers with tests/aks-tofu-output.json, the sample every other check renders
the settings from.

THE CASES:

- plan.sh: init with `-lockfile=readonly` and the backend file, plan with
  `-input=false`, the lock its MODE asks, the variables file and `-out` under
  $WORK_DIR, each from $SOURCE_DIR/$ROOT, the plan under `timeout
  --foreground --signal=INT`; a plan exiting 0 is nothing to change, 2
  something, and 1, 124 or 137 a failure that leaves apply.sh nothing; the
  plan's JSON in $WORK_DIR/plan.json and not in what was printed; `apply` mode
  waits for the lease and `plan` takes none; infra/cloudflare is planned as
  infra/azure is; another MODE, or a ROOT that is not infra/ and one
  directory, runs no Terraform; and an `ephemeral` block, in the root or in a
  module init installed, is refused before the plan, while the word in a
  comment, an argument or a function's name is not;
- record.py, run by this Python against an Entra and a Logs Ingestion API on
  loopback: one record of drift.tf's columns, by the rule, with the token Entra
  gave for the ingestion scope in exchange for the pod's; the differences
  counted; a 429, a 503 and a dropped connection sent again, five times in all,
  and a 400 once; nothing read or sent in `apply` mode; the commit taken from
  COMMIT or from the file COMMIT_FILE names, and neither, both or an absent file
  refused; nothing sent of an input it refuses; and no part of the plan printed or sent. CHECKS holds every check
  drift.tf's alert on a silent one waits for, and may hold more, so that a new
  check is sent before it is waited for;
- Terraform's environment: the ARM_ names from the pod's and the Task's, the
  switches, its data, HOME and TMPDIR under $WORK_DIR, no ARM_OIDC_TOKEN, and
  the checkout as it was; a missing or empty one of the four starts nothing;
- apply.sh: `plan` mode, nothing to change, and an unknown mode run no
  Terraform; `apply` with something to change applies the saved plan alone,
  under `timeout --foreground --signal=INT`, from infra/azure, and writes the
  outputs without printing them; a failed apply, a timeout among them, and an
  unwritable infra/azure, write none;
- render.sh and settings.sh: the ConfigMap settings.py renders, applied by the
  one `kubectl apply`; and neither does anything where nothing came before;
- fetch-terraform.py, imported: a `file:` archive this check makes, at its
  hash, leaves an executable `terraform` alone in $TOOLS_DIR, and at another
  hash leaves nothing; both architectures pinned, another refused; the version
  inside infra/azure/versions.tf's `required_version`;
- approvals.py, imported, with an `open_url` and a `sleep` of this check's:
  every case ends 0, prints neither the bearer nor anything of the body, and
  keeps an answer only at mode 0600. A 200 is kept, asked once as a GET of
  APPROVALS/COMMIT whose unredirected headers alone carry `Bearer <token>`,
  the token's blanks dropped, `Accept: application/json` and `User-Agent:
  chuggy-azure-apply`, and nothing else; a 404, 400, 401 or 302 is asked
  once and keeps nothing, an old ANSWER removed; one longer than ANSWER_MAX is not kept; a
  503 and a transport error are asked again, WAIT apart, ATTEMPTS times in
  all, which with TIMEOUT stay within a minute; and no bearer, a blank or
  non-printable one, a bad commit or an address that is not https of a path
  alone asks nothing. Its opener follows no redirect and adds no default
  header, urllib's `User-Agent` among them;
- read, not run: no file in cluster/aks/azure-apply spells `force-unlock`.

WHAT IT CANNOT SHOW. The real Terraform, and so whether its flags and the
azurerm backend and provider read the environment as the scripts set it; the
real archives against their pins; HTTPS; the workload identity token; and the
read-only root filesystem.
"""

import contextlib
import datetime
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(sys.argv[1])
DASH = sys.argv[2]
BUSYBOX_SH = sys.argv[3]
WORK = Path(sys.argv[4])
STEPS = ROOT / "cluster/aks/azure-apply"
OUTPUTS = json.loads((ROOT / "tests/aks-tofu-output.json").read_text())
PLAN_SECRET = "PLAN-JSON-SECRET"
TOKEN = "FEDERATED-TOKEN-VALUE"
POD = {
    "AZURE_CLIENT_ID": "11111111-1111-1111-1111-111111111111",
    "AZURE_TENANT_ID": "22222222-2222-2222-2222-222222222222",
    "ARM_SUBSCRIPTION_ID": "33333333-3333-3333-3333-333333333333",
}

failures = []


def check(condition, message):
    if not condition:
        failures.append(message)


TERRAFORM = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
here = Path(__file__).resolve().parent
config = json.loads((here / "config.json").read_text())
with open(config["log"], "a") as log:
    log.write(json.dumps({{"program": "terraform", "argv": sys.argv[1:],
                          "env": dict(os.environ), "cwd": os.getcwd(),
                          "under_timeout": "FAKE_TIMEOUT" in os.environ}}) + "\\n")
command = sys.argv[1]
status = config.get(command, 0)
if command == "plan" and status in (0, 2):
    out = [a for a in sys.argv if a.startswith("-out=")][0][len("-out="):]
    Path(out).write_text("a saved plan\\n")
if command == "show":
    print(json.dumps({{"format_version": "1.2", "variables": {{"v": {{"value": "{PLAN_SECRET}"}}}}}}))
if command == "output":
    sys.stdout.write(Path(config["outputs"]).read_text())
sys.exit(status)
"""

TIMEOUT = f"""#!{sys.executable}
import json, os, subprocess, sys
from pathlib import Path
here = Path(__file__).resolve().parent
config = json.loads((here / "config.json").read_text())
with open(config["log"], "a") as log:
    log.write(json.dumps({{"program": "timeout", "argv": sys.argv[1:], "cwd": os.getcwd()}}) + "\\n")
arguments = sys.argv[1:]
while arguments and arguments[0].startswith("-"):
    arguments.pop(0)
if config.get("timeout") is not None:
    sys.exit(config["timeout"])
status = subprocess.call(arguments[1:], env=dict(os.environ, FAKE_TIMEOUT="1"))
sys.exit(status)
"""

KUBECTL = f"""#!{sys.executable}
import json, os, sys
from pathlib import Path
here = Path(__file__).resolve().parent
config = json.loads((here / "config.json").read_text())
with open(config["log"], "a") as log:
    log.write(json.dumps({{"program": "kubectl", "argv": sys.argv[1:], "cwd": os.getcwd()}}) + "\\n")
"""


def executable(path, text):
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class Run:
    """One run's directories, fakes and environment."""

    def __init__(self, name, **config):
        self.base = WORK / name
        shutil.rmtree(self.base, ignore_errors=True)
        self.source = self.base / "source"
        self.infra = self.source / "infra/azure"
        self.work = self.base / "work"
        self.tools = self.base / "tools"
        self.providers = self.base / "providers"
        self.bin = self.base / "bin"
        for directory in (self.infra / "environments", self.work, self.tools, self.providers, self.bin):
            directory.mkdir(parents=True)
        (self.infra / "versions.tf").write_text("# the checkout\n")
        self.token = self.base / "token"
        self.token.write_text(TOKEN)
        self.log = self.base / "calls.jsonl"
        self.log.touch()
        config = dict(config, log=str(self.log), outputs=str(ROOT / "tests/aks-tofu-output.json"))
        for directory in (self.tools, self.bin):
            (directory / "config.json").write_text(json.dumps(config))
        executable(self.tools / "terraform", TERRAFORM)
        executable(self.bin / "timeout", TIMEOUT)
        executable(self.bin / "kubectl", KUBECTL)
        self.env = {
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "SOURCE_DIR": str(self.source),
            "WORK_DIR": str(self.work),
            "TOOLS_DIR": str(self.tools),
            "PROVIDERS_DIR": str(self.providers),
            "ROOT": "infra/azure",
            "MODE": "apply",
            "AZURE_FEDERATED_TOKEN_FILE": str(self.token),
            **POD,
        }

    def run(self, script, shell=None, **env):
        merged = {k: v for k, v in dict(self.env, **env).items() if v is not None}
        result = subprocess.run(
            [shell or DASH, str(STEPS / script)],
            env=merged, cwd=self.base, capture_output=True, text=True,
        )
        return result.returncode, result.stdout + result.stderr

    def calls(self, program=None):
        entries = [json.loads(line) for line in self.log.read_text().splitlines()]
        return [e for e in entries if program is None or e["program"] == program]

    def checkout(self):
        return sorted(str(p.relative_to(self.source)) for p in self.source.rglob("*"))


def terraform_commands(run):
    return [call["argv"][0] for call in run.calls("terraform")]


# plan.sh, something to change.
plan = Run("plan-some", plan=2)
before = plan.checkout()
status, printed = plan.run("plan.sh")
check(status == 0, f"plan.sh, plan exiting 2: exit {status}: {printed}")
check(terraform_commands(plan) == ["init", "plan", "show"], f"plan.sh ran {terraform_commands(plan)}")
for call in plan.calls("terraform"):
    check(call["cwd"] == str(plan.infra), f"terraform {call['argv'][0]} ran in {call['cwd']}")
init, planned, shown = plan.calls("terraform")[:3]
check("-lockfile=readonly" in init["argv"], f"init: {init['argv']}")
check("-backend-config=environments/production.backend.hcl" in init["argv"], f"init: {init['argv']}")
check(
    planned["argv"][1:] == [
        "-input=false", "-lock-timeout=5m", "-detailed-exitcode",
        "-var-file=environments/production.tfvars", f"-out={plan.work}/production.tfplan",
    ],
    f"plan: {planned['argv']}",
)
check(planned["under_timeout"], "plan did not run beneath timeout")
check(not init["under_timeout"] and not shown["under_timeout"], "init or show ran beneath timeout")
timeouts = plan.calls("timeout")
check(len(timeouts) == 1 and timeouts[0]["argv"][:2] == ["--foreground", "--signal=INT"],
      f"plan's timeout: {timeouts}")
check(shown["argv"] == ["show", "-json", f"{plan.work}/production.tfplan"], f"show: {shown['argv']}")
plan_json = plan.work / "plan.json"
check(plan_json.is_file() and PLAN_SECRET in plan_json.read_text(), "plan.json does not hold the plan's JSON")
check(PLAN_SECRET not in printed, "plan.sh printed the plan's JSON")
check((plan.work / "changes").read_text().strip() == "some", "plan exiting 2 is not recorded as some")
check(plan.checkout() == before, f"plan.sh changed the checkout: {plan.checkout()}")

# Terraform's environment, in each call.
for call in plan.calls("terraform"):
    env = call["env"]
    what = f"terraform {call['argv'][0]}"
    check(env.get("ARM_CLIENT_ID") == POD["AZURE_CLIENT_ID"], f"{what}: ARM_CLIENT_ID")
    check(env.get("ARM_TENANT_ID") == POD["AZURE_TENANT_ID"], f"{what}: ARM_TENANT_ID")
    check(env.get("ARM_SUBSCRIPTION_ID") == POD["ARM_SUBSCRIPTION_ID"], f"{what}: ARM_SUBSCRIPTION_ID")
    check(env.get("ARM_OIDC_TOKEN_FILE_PATH") == str(plan.token), f"{what}: ARM_OIDC_TOKEN_FILE_PATH")
    for name, value in (("ARM_USE_OIDC", "true"), ("ARM_USE_AKS_WORKLOAD_IDENTITY", "true"),
                        ("ARM_USE_CLI", "false"), ("TF_IN_AUTOMATION", "1"), ("CHECKPOINT_DISABLE", "1")):
        check(env.get(name) == value, f"{what}: {name} is {env.get(name)!r}, not {value!r}")
    for name in ("TF_DATA_DIR", "HOME", "TMPDIR"):
        check(env.get(name, "").startswith(f"{plan.work}/"), f"{what}: {name} is {env.get(name)!r}")
    check("ARM_OIDC_TOKEN" not in env, f"{what}: ARM_OIDC_TOKEN is set")
    check(TOKEN not in json.dumps(env), f"{what}: the token's value is in the environment")
    check(env["PATH"].split(":")[0] == str(plan.tools), f"{what}: TOOLS_DIR is not first on PATH")
    check(env.get("TF_PLUGIN_CACHE_DIR") == str(plan.providers), f"{what}: TF_PLUGIN_CACHE_DIR is {env.get('TF_PLUGIN_CACHE_DIR')!r}")

# A missing or empty one of the pod's three, the subscription or PROVIDERS_DIR starts nothing.
for name in ("AZURE_CLIENT_ID", "AZURE_TENANT_ID", "AZURE_FEDERATED_TOKEN_FILE", "ARM_SUBSCRIPTION_ID", "PROVIDERS_DIR"):
    for value, how in ((None, "unset"), ("", "empty")):
        missing = Run(f"missing-{name}-{how}", plan=2)
        status, printed = missing.run("plan.sh", **{name: value})
        check(status != 0 and not missing.calls(), f"plan.sh with {name} {how}: {status} {missing.calls()}")
        (missing.work / "changes").write_text("some\n")
        status, printed = missing.run("apply.sh", MODE="apply", **{name: value})
        check(status != 0 and not missing.calls(), f"apply.sh with {name} {how}: {status} {missing.calls()}")

# Nothing to change; and failures, which leave apply.sh nothing.
none = Run("plan-none", plan=0)
status, printed = none.run("plan.sh")
check(status == 0 and (none.work / "changes").read_text().strip() == "none", f"plan exiting 0: {status} {printed}")
for name, config in (("plan-1", {"plan": 1}), ("timeout-124", {"timeout": 124}), ("timeout-137", {"timeout": 137})):
    failed = Run(name, **config)
    status, printed = failed.run("plan.sh")
    check(status != 0, f"{name}: plan.sh exited 0")
    check(not (failed.work / "changes").exists(), f"{name}: plan.sh recorded changes")
    check("show" not in terraform_commands(failed), f"{name}: plan.sh showed a failed plan")
    before = len(failed.calls())
    status, printed = failed.run("apply.sh", MODE="apply")
    check(status != 0 and len(failed.calls()) == before, f"{name}: apply.sh after it: {status} {printed}")

# plan.sh in plan mode takes no lease, and is otherwise the apply's plan.
unlocked = Run("plan-mode", plan=2)
status, printed = unlocked.run("plan.sh", MODE="plan")
check(status == 0 and terraform_commands(unlocked) == ["init", "plan", "show"],
      f"plan.sh in plan mode: exit {status}, ran {terraform_commands(unlocked)}: {printed}")
check([a.replace(str(unlocked.work), "") for a in unlocked.calls("terraform")[1]["argv"]] == [
    "-lock=false" if a == "-lock-timeout=5m" else a.replace(str(plan.work), "") for a in planned["argv"]
], f"plan in plan mode: {unlocked.calls('terraform')[1]['argv']}")

# Another root, and modes and roots that are none.
other = Run("plan-cloudflare", plan=0)
(other.source / "infra/cloudflare").mkdir()
status, printed = other.run("plan.sh", MODE="plan", ROOT="infra/cloudflare")
check(status == 0 and {c["cwd"] for c in other.calls("terraform")} == {str(other.source / "infra/cloudflare")},
      f"plan.sh of infra/cloudflare: exit {status}: {[c['cwd'] for c in other.calls('terraform')]}: {printed}")
refusing = Run("plan-refused", plan=2)
(refusing.infra / "modules").mkdir()
(refusing.source / "infra/.hidden").mkdir()
for variable, values in (
    ("MODE", (None, "", "Plan", "destroy", "plan apply")),
    ("ROOT", (None, "", "infra", "infra/", "infra/.", "infra/..", "infra/.hidden", "infra/azure/", "infra/azure/modules",
              "infra/../infra/azure", "/infra/azure", "./infra/azure", "cluster/aks")),
):
    for value in values:
        status, printed = refusing.run("plan.sh", **{variable: value})
        check(status != 0 and not refusing.calls() and f"plan.sh: {variable} " in printed,
              f"plan.sh with {variable} {value!r}: {status} {refusing.calls()}: {printed}")

# An ephemeral block, wherever Terraform would load it from, is never planned.
EPHEMERAL = 'ephemeral "azapi_resource_action" "x" {\n  method = "POST"\n}\n'
for name, relative, text in (
    ("quoted", "source/infra/azure/extra.tf", EPHEMERAL),
    ("unquoted", "source/infra/azure/extra.tf", "  ephemeral azapi_resource_action x {}\n"),
    ("commented", "source/infra/azure/extra.tf", "/* a\n*/ ephemeral/**/azapi_resource_action x {}\n"),
    ("json", "source/infra/azure/extra.tf.json", '{"ephemeral": {"azapi_resource_action": {"x": {}}}}\n'),
    ("below", "source/infra/azure/m/extra.tf", EPHEMERAL),
    ("module", "work/terraform-data/modules/m/main.tf", EPHEMERAL),
):
    for mode in ("plan", "apply"):
        held = Run(f"ephemeral-{name}-{mode}", plan=2)
        (held.base / relative).parent.mkdir(parents=True, exist_ok=True)
        (held.base / relative).write_text(text)
        status, printed = held.run("plan.sh", MODE=mode)
        check(status != 0 and terraform_commands(held) == ["init"] and "ephemeral" in printed,
              f"plan.sh, ephemeral {name}, {mode}: exit {status}, ran {terraform_commands(held)}: {printed}")
        check(not (held.work / "changes").exists(), f"plan.sh, ephemeral {name}, {mode}: recorded changes")
named = Run("ephemeral-named", plan=2)
(named.infra / "extra.tf").write_text(
    '# ephemeral "x" "y" {\n/* prose on\nephemeral values */\nvariable "v" {\n  ephemeral = true\n}\n'
    'locals {\n  ephemeral = { a = 1 }\n  x = ephemeralasnull({})\n}\n')
status, printed = named.run("plan.sh")
check(status == 0 and terraform_commands(named) == ["init", "plan", "show"],
      f"plan.sh, ephemeral only named: exit {status}, ran {terraform_commands(named)}: {printed}")

# apply.sh: plan mode, nothing to change, and modes it does not know.
plan.log.write_text("")
status, printed = plan.run("apply.sh", MODE="plan")
check(status == 0 and not plan.calls(), f"apply.sh in plan mode: {status} {plan.calls()}")
none.log.write_text("")
status, printed = none.run("apply.sh", MODE="apply")
check(status == 0 and not none.calls(), f"apply.sh with nothing to change: {status} {none.calls()}")
for mode in (None, "", "Apply", "destroy"):
    status, printed = plan.run("apply.sh", MODE=mode)
    check(status != 0 and not plan.calls(), f"apply.sh with MODE {mode!r}: {status} {plan.calls()}")

# apply.sh with something to change, then render.sh and settings.sh.
before = plan.checkout()
status, printed = plan.run("apply.sh", MODE="apply")
check(status == 0, f"apply.sh: exit {status}: {printed}")
check(terraform_commands(plan) == ["apply", "output"], f"apply.sh ran {terraform_commands(plan)}")
applied, output = plan.calls("terraform")[:2]
check(applied["cwd"] == str(plan.infra) and output["cwd"] == str(plan.infra), "apply.sh ran outside infra/azure")
check([a for a in applied["argv"][1:] if not a.startswith("-")] == [f"{plan.work}/production.tfplan"],
      f"apply: {applied['argv']}")
check("-input=false" in applied["argv"] and "-lock-timeout=5m" in applied["argv"], f"apply: {applied['argv']}")
check(applied["under_timeout"] and not output["under_timeout"], "apply is not, or output is, beneath timeout")
timeouts = plan.calls("timeout")
check(len(timeouts) == 1 and timeouts[0]["argv"][:2] == ["--foreground", "--signal=INT"],
      f"apply's timeout: {timeouts}")
check(output["argv"] == ["output", "-json"], f"output: {output['argv']}")
outputs = plan.work / "outputs.json"
check(outputs.is_file() and json.loads(outputs.read_text()) == OUTPUTS, "outputs.json is not the outputs")
check(not any(name in printed for name in OUTPUTS), "apply.sh printed the outputs")
check(plan.checkout() == before, f"apply.sh changed the checkout: {plan.checkout()}")

spec = importlib.util.spec_from_file_location("settings", ROOT / "cluster/aks/settings.py")
settings = importlib.util.module_from_spec(spec)
spec.loader.exec_module(settings)
expected, _ = settings.render(OUTPUTS)
status, printed = plan.run("render.sh")
rendered = plan.work / "azure-settings.yaml"
check(status == 0 and rendered.is_file() and rendered.read_text() == expected, f"render.sh: {status} {printed}")
status, printed = plan.run("settings.sh", shell=BUSYBOX_SH)
check(status == 0, f"settings.sh: {status} {printed}")
check([c["argv"] for c in plan.calls("kubectl")] == [[
    "apply", "--server-side", "--field-manager=azure-settings", "--force-conflicts", "-f", str(rendered),
]], f"settings.sh: {plan.calls('kubectl')}")

# A failed apply writes no outputs, so nothing is rendered or applied after it.
for name, config in (("apply-1", {"apply": 1}), ("apply-timeout-124", {"timeout": 124})):
    failed = Run(name, plan=2)
    failed.run("plan.sh")
    for directory in (failed.bin, failed.tools):
        (directory / "config.json").write_text(json.dumps(dict(
            config, log=str(failed.log), outputs=str(ROOT / "tests/aks-tofu-output.json"))))
    status, printed = failed.run("apply.sh", MODE="apply")
    check(status != 0, f"{name}: apply.sh exited 0")
    check("output" not in terraform_commands(failed), f"{name}: outputs were read after a failed apply")
    check(not (failed.work / "outputs.json").exists(), f"{name}: outputs.json was written")
    failed.run("render.sh")
    check(not (failed.work / "azure-settings.yaml").exists(), f"{name}: settings were rendered")
    failed.run("settings.sh", shell=BUSYBOX_SH)
    check(not failed.calls("kubectl"), f"{name}: kubectl ran")

# An infra/azure Terraform could not leave errored.tfstate in.
if os.geteuid() != 0:
    locked = Run("unwritable", plan=2)
    locked.run("plan.sh")
    locked.log.write_text("")
    locked.infra.chmod(0o555)
    status, printed = locked.run("apply.sh", MODE="apply")
    locked.infra.chmod(0o755)
    check(status != 0 and not locked.calls(), f"apply.sh in an unwritable infra/azure: {status} {printed}")
else:
    failures.append("running as root, which writes anywhere: the unwritable case cannot run")

# fetch-terraform.py, imported as azure-apply-guard.py imports the guard.
spec = importlib.util.spec_from_file_location("fetch_terraform", STEPS / "fetch-terraform.py")
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)
archive_dir = WORK / "archive"
shutil.rmtree(archive_dir, ignore_errors=True)
archive_dir.mkdir()
archive = archive_dir / "terraform.zip"
with zipfile.ZipFile(archive, "w") as zipped:
    zipped.writestr("LICENSE.txt", "a licence\n")
    zipped.writestr("terraform", "#!/bin/sh\necho a terraform\n")
digest = hashlib.sha256(archive.read_bytes()).hexdigest()

tools = WORK / "tools-match"
shutil.rmtree(tools, ignore_errors=True)
tools.mkdir()
fetch.install(tools, archive.as_uri(), digest)
check(sorted(p.name for p in tools.iterdir()) == ["terraform"], f"a matching hash left {list(tools.iterdir())}")
installed = tools / "terraform"
check(installed.read_text() == "#!/bin/sh\necho a terraform\n", "terraform is not the archive's member")
check(os.access(installed, os.X_OK), "terraform is not executable")

tools = WORK / "tools-differ"
shutil.rmtree(tools, ignore_errors=True)
tools.mkdir()
try:
    fetch.install(tools, archive.as_uri(), "0" * 64)
    check(False, "a differing hash was installed")
except fetch.Refused:
    pass
check(not list(tools.iterdir()), f"a differing hash left {list(tools.iterdir())}")

check(set(fetch.PINS) == {"amd64", "arm64"}, f"pins: {sorted(fetch.PINS)}")
check(all(re.fullmatch(r"[0-9a-f]{64}", pin) for pin in fetch.PINS.values()), "a pin is not a SHA-256")
check(fetch.architecture("x86_64") == "amd64" and fetch.architecture("aarch64") == "arm64", "architectures")
try:
    fetch.architecture("riscv64")
    check(False, "an architecture with no pin was taken")
except fetch.Refused:
    pass

versions_tf = (ROOT / "infra/azure/versions.tf").read_text()
floor, ceiling = re.search(r'required_version = ">= ([\d.]+), <= ([\d.]+)"', versions_tf).groups()


def version(text):
    return tuple(int(part) for part in text.split("."))


pinned = version(fetch.VERSION)
check(version(floor) <= pinned[: len(version(floor))] and pinned <= version(ceiling),
      f"Terraform {fetch.VERSION} is outside >= {floor}, <= {ceiling}")

# approvals.py, imported, asking a stand-in for chuggy.
spec = importlib.util.spec_from_file_location("approvals", STEPS / "approvals.py")
approvals = importlib.util.module_from_spec(spec)
spec.loader.exec_module(approvals)
BEARER_TOKEN = "REPORTER-BEARER-VALUE"
BODY_MARKER = "ANSWER-BODY-MARKER"
APPROVALS = "https://app.chug.gy/api/v1/tenants/vteng/projects/chuggy/actions/apply-azure/approvals"
ASKED_COMMIT = "c" * 40
BODY = json.dumps({"commit": ASKED_COMMIT, "approved": [], "excluded": [], "complete": False,
                   "marker": BODY_MARKER}).encode()


class Answered:
    """A response as urlopen gives one."""

    def __init__(self, status, body):
        self.status, self.body = status, body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, size=-1):
        return self.body if size < 0 else self.body[:size]


# The token with blanks about it and within it, which chuggy drops.
BEARER_FILE = " REPORTER-BEARER \t-VAL\r\nUE\n"


def ask_approvals(name, answers, bearer=BEARER_FILE, **env):
    """Run approvals.main with `answers` given in turn, the last repeated:
    a status, (200, body) or an exception. (exit, printed, asked, sleeps,
    the answer kept or None)."""
    base = WORK / f"approvals-{name}"
    shutil.rmtree(base, ignore_errors=True)
    base.mkdir(parents=True)
    bearer_path = base / "token"
    if bearer is not None:
        bearer_path.write_bytes(bearer.encode() if isinstance(bearer, str) else bearer)
    answer = base / "approvals.json"
    if "ANSWER" not in env:
        answer.write_text("an old answer")
    environ = {"APPROVALS": APPROVALS, "COMMIT": ASKED_COMMIT, "BEARER": str(bearer_path), "ANSWER": str(answer)}
    environ = {k: v for k, v in dict(environ, **env).items() if v is not None}
    asked, sleeps, pending = [], [], list(answers)

    def open_url(request, timeout):
        asked.append((request, timeout))
        given = pending.pop(0) if len(pending) > 1 else pending[0]
        if isinstance(given, BaseException):
            raise given
        status, body = given if isinstance(given, tuple) else (given, BODY)
        if status != 200:
            raise urllib.error.HTTPError(request.full_url, status, "an answer", {}, io.BytesIO(body))
        return Answered(status, body)

    printed = io.StringIO()
    with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
        status = approvals.main(environ, open_url=open_url, sleep=sleeps.append)
    printed = printed.getvalue()
    check(status == 0, f"approvals, {name}: exit {status}")
    check(BEARER_TOKEN not in printed, f"approvals, {name}: printed the bearer")
    check(BODY_MARKER not in printed, f"approvals, {name}: printed the body")
    check(all(line.startswith("approvals: ") for line in printed.splitlines()),
          f"approvals, {name}: printed {printed!r}")
    kept = None
    if answer.exists():
        mode = stat.S_IMODE(answer.stat().st_mode)
        check(mode == 0o600, f"approvals, {name}: kept at mode {mode:o}")
        kept = answer.read_bytes()
    return printed, asked, sleeps, kept


printed, asked, sleeps, kept = ask_approvals("200", [200])
check(kept == BODY, f"approvals, 200: kept {kept!r}")
check(printed == f"approvals: chuggy answered 200, {len(BODY)} bytes, kept for the guard\n",
      f"approvals, 200: printed {printed!r}")
check(len(asked) == 1 and not sleeps, f"approvals, 200: asked {len(asked)} times, slept {sleeps}")
if asked:
    request, timeout = asked[0]
    check(request.get_method() == "GET" and request.full_url == f"{APPROVALS}/{ASKED_COMMIT}",
          f"approvals, 200: asked {request.get_method()} {request.full_url}")
    check(request.unredirected_hdrs == {"Authorization": f"Bearer {BEARER_TOKEN}", "Accept": "application/json",
                                        "User-agent": "chuggy-azure-apply"},
          f"approvals, 200: unredirected headers {sorted(request.unredirected_hdrs)}")
    check(request.headers == {} and request.data is None, "approvals, 200: a redirected header or a body")
    check(timeout == approvals.TIMEOUT, f"approvals, 200: a timeout of {timeout}")

for status in (404, 400, 401, 302):
    printed, asked, sleeps, kept = ask_approvals(str(status), [status])
    check(len(asked) == 1 and not sleeps and kept is None,
          f"approvals, {status}: asked {len(asked)} times, kept {kept!r}")
    check(f"chuggy answered {status}, so nothing is approved" in printed, f"approvals, {status}: {printed!r}")

printed, asked, sleeps, kept = ask_approvals("at-most", [(200, b" " * approvals.ANSWER_MAX)])
check(kept is not None and len(kept) == approvals.ANSWER_MAX, "approvals, ANSWER_MAX bytes: not kept")
printed, asked, sleeps, kept = ask_approvals("too-long", [(200, BODY + b" " * approvals.ANSWER_MAX)])
check(len(asked) == 1 and kept is None, f"approvals, over ANSWER_MAX: asked {len(asked)} times, kept {kept is not None}")

printed, asked, sleeps, kept = ask_approvals("503-503-200", [503, 503, 200])
check(kept == BODY and len(asked) == 3 and sleeps == [approvals.WAIT] * 2,
      f"approvals, 503, 503, 200: asked {len(asked)}, slept {sleeps}, kept {kept is not None}")
for name, given in (("503", 503), ("URLError", urllib.error.URLError("refused")), ("timeout", TimeoutError())):
    printed, asked, sleeps, kept = ask_approvals(f"{name}-throughout", [given])
    check(len(asked) == approvals.ATTEMPTS and sleeps == [approvals.WAIT] * (approvals.ATTEMPTS - 1)
          and kept is None, f"approvals, {name} throughout: asked {len(asked)}, slept {sleeps}")
check(approvals.ATTEMPTS * approvals.TIMEOUT + (approvals.ATTEMPTS - 1) * approvals.WAIT <= 60,
      "approvals: ATTEMPTS, TIMEOUT and WAIT bound the step past a minute")
printed, asked, sleeps, kept = ask_approvals("raised", [ValueError(BEARER_TOKEN)])
check(len(asked) == 1 and kept is None and "ValueError" in printed, f"approvals, an exception: {printed!r}")

for name, bearer, env in (
    ("no-bearer", None, {}),
    ("empty-bearer", "", {}),
    ("blank-bearer", " \t\r\n", {}),
    ("vertical-tab", "two\x0bwords", {}),
    ("no-break-space", "two words", {}),
    ("non-ascii", "tokén", {}),
    ("control", "tok\x00en", {}),
    ("short-commit", BEARER_TOKEN, {"COMMIT": "c" * 39}),
    ("long-commit", BEARER_TOKEN, {"COMMIT": "c" * 64}),
    ("uppercase-commit", BEARER_TOKEN, {"COMMIT": "C" * 40}),
    ("commit-newline", BEARER_TOKEN, {"COMMIT": "c" * 40 + "\n"}),
    ("no-commit", BEARER_TOKEN, {"COMMIT": None}),
    ("http", BEARER_TOKEN, {"APPROVALS": "http" + APPROVALS[len("https"):]}),
    ("query", BEARER_TOKEN, {"APPROVALS": APPROVALS + "?x=1"}),
    ("user", BEARER_TOKEN, {"APPROVALS": "https://u@app.chug.gy/approvals"}),
    ("no-path", BEARER_TOKEN, {"APPROVALS": "https://app.chug.gy"}),
    ("no-approvals", BEARER_TOKEN, {"APPROVALS": None}),
):
    printed, asked, sleeps, kept = ask_approvals(name, [200], bearer=bearer, **env)
    check(not asked and kept is None, f"approvals, {name}: asked {len(asked)} times, kept {kept is not None}")

printed, asked, sleeps, kept = ask_approvals("no-answer", [200], ANSWER=None)
check(not asked, f"approvals, no ANSWER: asked {len(asked)} times")

proxied = {k: os.environ.get(k) for k in ("https_proxy", "HTTPS_PROXY")}
os.environ.update({k: "http://proxy.invalid:3128" for k in proxied})
try:
    opener = approvals.build_opener()
finally:
    for k, v in proxied.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
redirects = [h for h in opener.handlers if isinstance(h, urllib.request.HTTPRedirectHandler)]
check(len(redirects) == 1 and type(redirects[0]) is not urllib.request.HTTPRedirectHandler,
      f"approvals: the opener's redirect handlers are {[type(h).__name__ for h in redirects]}")
if redirects:
    request = urllib.request.Request(f"{APPROVALS}/{ASKED_COMMIT}")
    check(redirects[0].redirect_request(request, None, 302, "Found", {}, "https://elsewhere.invalid/") is None,
          "approvals: the redirect handler follows a redirect")
proxies = [h for h in opener.handlers if isinstance(h, urllib.request.ProxyHandler)]
check(all(h.proxies == {} for h in proxies), "approvals: the opener takes a proxy from the environment")
check(opener.addheaders == [], f"approvals: the opener adds default headers {[k for k, _ in opener.addheaders]}")

# record.py, against an Entra and a Logs Ingestion API of this check's.
DRIFT_TF = (ROOT / "infra/azure/drift.tf").read_text()
declared = re.search(r"drift_columns = \{(.*?)\n  \}", DRIFT_TF, re.S)
COLUMNS = dict(re.findall(r'^\s*(\w+)\s*=\s*"(\w+)"', declared.group(1), re.M)) if declared else {}
check(bool(COLUMNS), "infra/azure/drift.tf declares no drift_columns")
STREAMS = re.findall(r'stream_name\s*=\s*"([^"]+)"', DRIFT_TF)
check(len(STREAMS) == 1, f"infra/azure/drift.tf declares the streams {STREAMS}, not one")
waited = re.findall(r"datatable\(Check: string\) (\[[^\]]*\])", DRIFT_TF)
check(len(waited) == 1, f"infra/azure/drift.tf lists its checks {len(waited)} times, not once")
listed = re.search(r"^CHECKS = (\{.*\})$", (STEPS / "record.py").read_text(), re.M)
check(listed is not None, "record.py has no CHECKS on one line")
if listed and waited:
    unsent = set(json.loads(waited[0])) - set(re.findall(r'"([^"]+)"', listed.group(1)))
    check(not unsent, f"drift.tf's alert waits for {sorted(unsent)}, which record.py refuses to send")

RULE = "dcr-00000000000000000000000000000001"
DRIFT_COMMIT = "d" * 40
ISSUED = "ISSUED-ACCESS-TOKEN"


class Azure(BaseHTTPRequestHandler):
    """Entra's token endpoint, and the Logs Ingestion API answering `answers`
    in turn and then 204; `drop` closes the connection with no answer."""

    tokens, sends, answers = [], [], []

    def log_message(self, *arguments):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        status, answer = 204, b""
        if self.path == f"/{POD['AZURE_TENANT_ID']}/oauth2/v2.0/token":
            Azure.tokens.append(dict(urllib.parse.parse_qsl(body)))
            status, answer = 200, json.dumps({"access_token": ISSUED}).encode()
        else:
            Azure.sends.append((self.path, dict(self.headers), body))
            if Azure.answers:
                status = Azure.answers.pop(0)
        if status == "drop":
            self.close_connection = True
            return
        self.send_response(status)
        if status in (429, 503):
            self.send_header("Retry-After", "0")
        if status != 204:
            self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)


server = ThreadingHTTPServer(("127.0.0.1", 0), Azure)
threading.Thread(target=server.serve_forever, daemon=True).start()
AZURE = f"http://127.0.0.1:{server.server_address[1]}"


def resource(*actions):
    return {"address": f"a.{PLAN_SECRET}", "change": {"actions": list(actions), "before": {"p": PLAN_SECRET}, "after": None}}


def output(*actions):
    return {"actions": list(actions), "before": PLAN_SECRET, "after": PLAN_SECRET}


UNCHANGED = [resource("no-op"), resource("no-op"), resource("read")]
DRIFTED = {
    "resource_changes": [*UNCHANGED, resource("update"), resource("delete", "create"), resource("create")],
    "output_changes": {"same": output("no-op"), "moved": output("update")},
}
QUIET = {"resource_changes": UNCHANGED, "output_changes": {"same": output("no-op")}}


def recorded(name, changes="some", plan=DRIFTED, answers=(), commit_file=None, **env):
    """Run record.py over what plan.sh would have left, and `commit_file` in
    the file `commit` of the directory it runs in. (exit, printed)."""
    base = WORK / f"record-{name}"
    shutil.rmtree(base, ignore_errors=True)
    base.mkdir(parents=True)
    (base / "token").write_text(TOKEN)
    if changes is not None:
        (base / "changes").write_text(changes)
    if plan is not None:
        (base / "plan.json").write_text(plan if isinstance(plan, str) else json.dumps(plan))
    if commit_file is not None:
        (base / "commit").write_text(commit_file)
    environ = {
        "MODE": "plan", "CHECK": "infra/azure", "COMMIT": DRIFT_COMMIT, "WORK_DIR": str(base),
        "LOGS_INGESTION_ENDPOINT": AZURE, "DRIFT_RULE_ID": RULE, "AZURE_AUTHORITY_HOST": f"{AZURE}/",
        "AZURE_FEDERATED_TOKEN_FILE": str(base / "token"), "AZURE_CLIENT_ID": POD["AZURE_CLIENT_ID"],
        "AZURE_TENANT_ID": POD["AZURE_TENANT_ID"], "no_proxy": "127.0.0.1",
    }
    Azure.tokens.clear()
    Azure.sends.clear()
    Azure.answers[:] = answers
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(STEPS / "record.py")], cwd=base, capture_output=True, text=True,
        env={k: v for k, v in dict(environ, **env).items() if v is not None},
    )
    printed = result.stdout + result.stderr
    for secret in (PLAN_SECRET, TOKEN, ISSUED):
        check(secret not in printed, f"record.py, {name}: printed {secret}: {printed}")
    check(PLAN_SECRET not in json.dumps([Azure.tokens, Azure.sends]), f"record.py, {name}: sent the plan's {PLAN_SECRET}")
    return result.returncode, printed


def sends(name, differences, times=1, root="infra/azure", **case):
    """One record sent, the same `times` times, of what was found."""
    status, printed = recorded(name, CHECK=root, **case)
    check(status == 0 and printed == f"record: sent {root} at {DRIFT_COMMIT}: {differences} differences\n",
          f"record.py, {name}: exit {status}, printed {printed!r}")
    check(len(Azure.sends) == times and len({body for _, _, body in Azure.sends}) == 1,
          f"record.py, {name}: sent {[body for _, _, body in Azure.sends]}, not one record {times} times")
    check(Azure.tokens == [{
        "grant_type": "client_credentials", "client_id": POD["AZURE_CLIENT_ID"],
        "scope": "https://monitor.azure.com//.default",
        "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer", "client_assertion": TOKEN,
    }], f"record.py, {name}: asked Entra {Azure.tokens}")
    for path, headers, body in Azure.sends:
        check(path == f"/dataCollectionRules/{RULE}/streams/{STREAMS[0]}?api-version=2023-01-01",
              f"record.py, {name}: sent to {path}")
        check((headers.get("Authorization"), headers.get("Content-Type")) == (f"Bearer {ISSUED}", "application/json"),
              f"record.py, {name}: sent with {headers}")
        records = json.loads(body)
        check(len(records) == 1 and set(records[0]) == set(COLUMNS), f"record.py, {name}: sent {body}, not one of {COLUMNS}")
        sent = dict(records[0])
        arrived = datetime.datetime.fromisoformat(sent.pop("TimeGenerated", "1970-01-01T00:00:00+00:00"))
        check(abs((datetime.datetime.now(datetime.timezone.utc) - arrived).total_seconds()) < 300,
              f"record.py, {name}: generated at {arrived}")
        check(sent == {"Check": root, "Commit": DRIFT_COMMIT, "Differences": differences}, f"record.py, {name}: sent {body}")


sends("drifted", 4)
sends("none", 0, changes="none\n", plan=QUIET)
sends("no-ops-and-reads", 1, plan=QUIET)
sends("cloudflare", 4, root="infra/cloudflare")
sends("commit-file", 4, root="infra/cloudflare", COMMIT=None, COMMIT_FILE="commit", commit_file=f"{DRIFT_COMMIT}\n")
sends("no-output-changes", 3, plan={"resource_changes": DRIFTED["resource_changes"]})
sends("no-resource-changes", 1, plan={"output_changes": DRIFTED["output_changes"]})
sends("429", 4, times=2, answers=[429])
sends("503-503", 4, times=3, answers=[503, 503])
sends("dropped", 4, times=2, answers=["drop"])
for name, answers, times in (("400", [400], 1), ("503-throughout", [503] * 5, 5)):
    status, printed = recorded(name, answers=answers)
    check(status == 1 and len(Azure.sends) == times and "record: sent" not in printed,
          f"record.py, {name}: exit {status}, sent {len(Azure.sends)} times, not {times}: {printed}")

status, printed = recorded("apply-mode", changes=None, plan=None, MODE="apply", CHECK=None, COMMIT=None, WORK_DIR=None)
check(status == 0 and printed == "record: MODE is apply, so nothing is recorded\n" and not Azure.tokens + Azure.sends,
      f"record.py in apply mode, given nothing: exit {status}, sent {Azure.sends}: {printed}")
status, printed = recorded("apply-mode-drifted", MODE="apply")
check(status == 0 and not Azure.tokens + Azure.sends, f"record.py in apply mode: exit {status}, sent {Azure.sends}: {printed}")

for name, case in {
    "no-mode": {"MODE": None},
    "another-mode": {"MODE": "Plan"},
    "no-check": {"CHECK": None},
    "another-check": {"CHECK": "infra/identity"},
    "no-commit": {"COMMIT": None},
    "short-commit": {"COMMIT": "d" * 39},
    "long-commit": {"COMMIT": "d" * 41},
    "uppercase-commit": {"COMMIT": "D" * 40},
    "commit-newline": {"COMMIT": "d" * 40 + "\n"},
    "both-commits": {"COMMIT_FILE": "commit", "commit_file": DRIFT_COMMIT},
    "no-commit-file": {"COMMIT": None, "COMMIT_FILE": "commit"},
    "empty-commit-file": {"COMMIT": None, "COMMIT_FILE": "commit", "commit_file": ""},
    "short-commit-file": {"COMMIT": None, "COMMIT_FILE": "commit", "commit_file": "d" * 39},
    "no-changes": {"changes": None},
    "empty-changes": {"changes": ""},
    "other-changes": {"changes": PLAN_SECRET},
    "no-plan": {"plan": None},
    "no-plan-none": {"changes": "none", "plan": None},
    "not-json": {"plan": f'{{"v": {PLAN_SECRET}'},
    "not-an-object": {"plan": [PLAN_SECRET]},
    "resources-not-a-list": {"plan": dict(DRIFTED, resource_changes={PLAN_SECRET: PLAN_SECRET})},
    "resources-null": {"plan": dict(DRIFTED, resource_changes=None)},
    "outputs-not-an-object": {"plan": dict(DRIFTED, output_changes=[PLAN_SECRET])},
    "resource-not-an-object": {"plan": dict(DRIFTED, resource_changes=[PLAN_SECRET])},
    "actions-not-a-list": {"plan": dict(DRIFTED, output_changes={PLAN_SECRET: {"actions": PLAN_SECRET}})},
    "no-rule": {"DRIFT_RULE_ID": None},
    "empty-rule": {"DRIFT_RULE_ID": ""},
    "no-endpoint": {"LOGS_INGESTION_ENDPOINT": None},
}.items():
    status, printed = recorded(name, **case)
    check(status == 1 and not Azure.sends and printed.startswith("record: nothing is recorded: "),
          f"record.py, {name}: exit {status}, sent {Azure.sends}: {printed}")

spec = importlib.util.spec_from_file_location("record", STEPS / "record.py")
record = importlib.util.module_from_spec(spec)
spec.loader.exec_module(record)
for given, wait in (("0", 0), ("7", 7), ("3600", 60), ("-1", 0), (None, 8), ("Wed, 21 Oct 2026 07:28:00 GMT", 8)):
    check(record.backoff(given, 3) == wait, f"record.py waits {record.backoff(given, 3)} for Retry-After {given!r}, not {wait}")
server.shutdown()

# Read, not run.
for path in sorted(STEPS.rglob("*")):
    if path.is_file():
        check(b"force-unlock" not in path.read_bytes(), f"{path.relative_to(ROOT)} spells force-unlock")

for failure in failures:
    print(f"azure-apply-steps: {failure}", file=sys.stderr)
if failures:
    sys.exit(1)
print("azure-apply-steps: the applier's steps run as their cases ask")
