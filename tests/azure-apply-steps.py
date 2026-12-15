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
  `-input=false`, `-lock-timeout`, the variables file and `-out` under
  $WORK_DIR, each from $SOURCE_DIR/infra/azure, the plan under `timeout
  --foreground --signal=INT`; a plan exiting 0 is nothing to change, 2
  something, and 1, 124 or 137 a failure that leaves apply.sh nothing; the
  plan's JSON in $WORK_DIR/plan.json and not in what was printed;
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
- read, not run: no file in cluster/aks/azure-apply spells `force-unlock`.

WHAT IT CANNOT SHOW. The real Terraform, and so whether its flags and the
azurerm backend and provider read the environment as the scripts set it; the
real archives against their pins; HTTPS; the workload identity token; and the
read-only root filesystem.
"""

import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import zipfile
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
        self.bin = self.base / "bin"
        for directory in (self.infra / "environments", self.work, self.tools, self.bin):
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

# A missing or empty one of the pod's three, or the subscription, starts nothing.
for name in ("AZURE_CLIENT_ID", "AZURE_TENANT_ID", "AZURE_FEDERATED_TOKEN_FILE", "ARM_SUBSCRIPTION_ID"):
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

# Read, not run.
for path in sorted(STEPS.rglob("*")):
    if path.is_file():
        check(b"force-unlock" not in path.read_bytes(), f"{path.relative_to(ROOT)} spells force-unlock")

for failure in failures:
    print(f"azure-apply-steps: {failure}", file=sys.stderr)
if failures:
    sys.exit(1)
print("azure-apply-steps: the applier's steps run as their cases ask")
