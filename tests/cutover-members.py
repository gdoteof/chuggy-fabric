#!/usr/bin/env python3
"""Run cutover/members/switch-to-chug-gy.mjs as a member runs it, against a
home this makes and stand-ins for systemctl, launchctl and the runner's CLI.

    cutover-members.py <node> <switch-to-chug-gy.mjs> <work directory>

WHAT IS STOOD IN FOR. `systemctl --user show` and `restart`, and `launchctl
print` and `kickstart -k`, answer from a state file each case writes, and log
each restart. The runner's CLI is a script that, for `doctor --pool <file>`,
prints the poll line from the file's own `planeUrl`, or for a tenant named
`broken` prints the pool's client secret and no poll line. The Mac's path is
run on Linux by CHUGGY_SWITCH_PLATFORM, the one seam the script has.

THE CASES:

- a dry run changes no byte of any file, restarts nothing and runs no doctor;
  it names what each file would change, a chat host's restart ending its
  sessions, a file left as it is for a value that is neither gtr's nor
  chug.gy's and for not being JSON, a sign-in for chuggy.vteng.io, and
  runner.json's mention of vteng.io;
- `--apply` switches exactly the four keys of each file whose keys are each
  gtr's or chug.gy's, keeping every other key, its order and the file's mode;
  restarts the running or failed unit named for each switched file and no
  other, leaving a stopped one stopped; checks every file on chug.gy with the
  doctor its unit runs; leaves the others' bytes alone and exits 1 for them;
  and a second run changes and restarts nothing;
- on Linux the pool files are under $XDG_CONFIG_HOME where it is set; the
  unit 0.1 wrote, `chuggy-linux.service`, is restarted for the file its
  ExecStart names; a file no unit serves is checked with `chuggy-linux` on
  PATH; a unit that comes back failed, and a doctor that does not see the
  poll, each say so and exit 1; and a doctor's output is printed with the
  pool's client secret taken out;
- on a Mac, an agent is kickstarted in `gui/<uid>` where its plist is the
  desktop session's and loaded there, in `user/<uid>` where it is the
  background session's or loaded only there, and not at all where it is
  loaded nowhere; $XDG_CONFIG_HOME is not read; and its doctor is the one its
  plist's ProgramArguments run;
- no case's output holds a client secret, a sign-in file's contents, or a
  file that is not JSON.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

NODE = Path(sys.argv[1]).resolve()
SCRIPT = Path(sys.argv[2]).resolve()
WORK = Path(sys.argv[3]).resolve()
UID = os.getuid()

OLD = {
    "tokenUrl": "https://auth.vteng.io/oauth2/token",
    "audience": "https://chuggy.vteng.io/api",
    "planeUrl": "https://chuggy-pool.vteng.io/",
    "registryHost": "chuggy-registry.vteng.io",
}
NEW = {
    "tokenUrl": "https://auth.chug.gy/oauth2/token",
    "audience": "https://app.chug.gy/api",
    "planeUrl": "https://pool.chug.gy/",
    "registryHost": "registry.chug.gy",
}
ANSWERED = "https://pool.chug.gy/ answered a poll"
SECRET = "SECRET-"

FAILURES = []


def report(case, message):
    FAILURES.append(f"FAIL {case}: {message}")
    print(f"FAIL {case}: {message}", file=sys.stderr)


SYSTEMCTL = """#!{python}
import json, os, sys
path = os.environ["SHIM_STATE"]
state = json.load(open(path))
argv = sys.argv[1:]
if argv[:1] != ["--user"]:
    sys.exit(1)
units = state.setdefault("units", {{}})
if argv[1] == "show":
    unit = units.get(argv[2], {{"LoadState": "not-found", "ActiveState": "inactive", "FragmentPath": ""}})
    print(f"LoadState={{unit['LoadState']}}")
    print(f"ActiveState={{unit['ActiveState']}}")
    print("SubState=running" if unit["ActiveState"] == "active" else "SubState=dead")
    print(f"FragmentPath={{unit.get('FragmentPath', '')}}")
elif argv[1] == "restart":
    open(os.environ["SHIM_LOG"], "a").write(f"systemctl restart {{argv[2]}}\\n")
    unit = units[argv[2]]
    unit["ActiveState"] = unit.get("AfterRestart", "active")
    json.dump(state, open(path, "w"))
else:
    sys.exit(1)
"""

LAUNCHCTL = """#!{python}
import json, os, sys
path = os.environ["SHIM_STATE"]
state = json.load(open(path))
loaded = state.setdefault("loaded", {{}})
argv = sys.argv[1:]
if argv[0] == "print":
    if argv[1] not in loaded:
        print(f"Could not find service in domain for port", file=sys.stderr)
        sys.exit(113)
    print(f"{{argv[1]}} = {{{{\\n\\tstate = {{loaded[argv[1]]}}\\n}}}}")
elif argv[:2] == ["kickstart", "-k"]:
    open(os.environ["SHIM_LOG"], "a").write(f"launchctl kickstart {{argv[2]}}\\n")
    if argv[2] not in loaded:
        sys.exit(113)
    loaded[argv[2]] = "running"
    json.dump(state, open(path, "w"))
else:
    sys.exit(1)
"""

CLI = """import {{ appendFileSync, readFileSync }} from "node:fs";
const [command, flag, file] = process.argv.slice(2);
appendFileSync(process.env.SHIM_LOG, `doctor ${{process.argv[1]}} ${{file}}\\n`);
if (command !== "doctor" || flag !== "--pool") process.exit(64);
const pool = JSON.parse(readFileSync(file, "utf8"));
if (pool.tenant === "broken") {{
  console.log(`  fail  pool token: the issuer refused client ${{pool.clientId}} with ${{pool.clientSecret}}`);
  process.exit(1);
}}
console.log(`  ok    pool token: issued by ${{pool.tokenUrl}}`);
console.log(`  ok    plane: ${{pool.planeUrl}} answered a poll`);
"""


class Home:
    """A member's home, its stand-ins on PATH, and their state and log."""

    def __init__(self, case):
        self.case = case
        self.root = WORK / case.replace(" ", "-")
        shutil.rmtree(self.root, ignore_errors=True)
        self.home = self.root / "home"
        self.bin = self.root / "bin"
        self.bin.mkdir(parents=True)
        self.home.mkdir()
        self.state_file = self.root / "state.json"
        self.log_file = self.root / "log"
        self.log_file.write_text("")
        self.state = {"units": {}, "loaded": {}}
        self.cli = self.root / "cli.mjs"
        self.cli.write_text(CLI.format())
        for name, text in (("systemctl", SYSTEMCTL), ("launchctl", LAUNCHCTL)):
            shim = self.bin / name
            shim.write_text(text.format(python=sys.executable))
            shim.chmod(0o755)
        on_path = self.bin / "chuggy-linux"
        on_path.write_text(f"#!/bin/sh\nexec {NODE} {self.cli} \"$@\"\n")
        on_path.chmod(0o755)
        self.secrets = 0

    def pool(self, directory, name, kind="Personal", tenant="vteng", values=None):
        self.secrets += 1
        pool = {
            "tenant": tenant,
            "kind": kind,
            "owner": f"21:https://auth.vteng.io{tenant}-{self.secrets}",
            "capabilities": ["Work"],
            **(values if values is not None else OLD),
            "clientId": f"client-{self.secrets}",
            "clientSecret": f"{SECRET}{self.secrets}",
            "host": "workstation",
        }
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_text(json.dumps(pool, indent=2) + "\n")
        path.chmod(0o600)
        return path

    def unit(self, name, pool_file, state, after_restart=None):
        units = self.home / ".config" / "systemd" / "user"
        units.mkdir(parents=True, exist_ok=True)
        fragment = units / name
        fragment.write_text(
            "[Service]\n"
            f'ExecStart="{NODE}" "{self.cli}" "run" "--pool" "{pool_file}"\n'
        )
        self.state["units"][name] = {
            "LoadState": "loaded",
            "ActiveState": state,
            "FragmentPath": str(fragment),
            **({"AfterRestart": after_restart} if after_restart else {}),
        }

    def agent(self, pool_file, background, loaded_in=None):
        label = f"chuggy-darwin.{pool_file.name.removesuffix('.json')}"
        agents = self.home / "Library" / "LaunchAgents"
        agents.mkdir(parents=True, exist_ok=True)
        session = (
            "  <key>LimitLoadToSessionType</key>\n  <string>Background</string>\n" if background else ""
        )
        (agents / f"{label}.plist").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0">\n<dict>\n'
            f"  <key>Label</key>\n  <string>{label}</string>\n"
            "  <key>ProgramArguments</key>\n  <array>\n"
            f"    <string>{NODE}</string>\n    <string>{self.cli}</string>\n"
            f"    <string>run</string>\n    <string>--pool</string>\n    <string>{pool_file}</string>\n"
            f"  </array>\n{session}</dict>\n</plist>\n"
        )
        if loaded_in:
            self.state["loaded"][f"{loaded_in}/{UID}/{label}"] = "running"
        return label

    def run(self, *args, env=None):
        self.state_file.write_text(json.dumps(self.state))
        completed = subprocess.run(
            [str(NODE), str(SCRIPT), *args],
            env={
                "PATH": f"{self.bin}:{os.environ['PATH']}",
                "HOME": str(self.home),
                "SHIM_STATE": str(self.state_file),
                "SHIM_LOG": str(self.log_file),
                **(env or {}),
            },
            capture_output=True,
            text=True,
            timeout=300,
        )
        self.state = json.loads(self.state_file.read_text())
        output = completed.stdout + completed.stderr
        if SECRET in output or "ory_rt_" in output:
            report(self.case, f"its output holds a credential:\n{output}")
        return completed.returncode, output

    def log(self):
        return self.log_file.read_text().splitlines()


def snapshot(*paths):
    return {path: path.read_bytes() for path in paths}


def line_for(output, name):
    found = [line for line in output.splitlines() if name in line and line.startswith("- ")]
    return found[0] if found else ""


def switched_as_wanted(case, path, before):
    old = json.loads(before)
    new = json.loads(path.read_text())
    wanted = {key: NEW.get(key, value) for key, value in old.items()}
    if new != wanted or list(new) != list(old):
        report(case, f"{path.name} is {new}, not {wanted}")
    if stat.S_IMODE(path.stat().st_mode) != 0o600:
        report(case, f"{path.name} is mode {oct(stat.S_IMODE(path.stat().st_mode))}, not 0o600")


def linux_member(case):
    member = Home(case)
    pools = member.home / ".config" / "chuggy" / "pools"
    files = {
        "running": member.pool(pools, "running.json"),
        "chat": member.pool(pools, "chat.chat.host.json", kind="ChatHost"),
        "done": member.pool(pools, "done.json", values=NEW),
        "stopped": member.pool(pools, "stopped.json"),
        "odd": member.pool(pools, "odd.json", values={**OLD, "planeUrl": "https://chuggy-pool.vteng.io"}),
    }
    files["raw"] = pools / "raw.json"
    files["raw"].write_text(f"ory_rt_{SECRET}raw\n")
    member.unit("chuggy-linux-running.service", files["running"], "active")
    member.unit("chuggy-linux-chat.chat.host.service", files["chat"], "failed")
    member.unit("chuggy-linux-done.service", files["done"], "active")
    member.unit("chuggy-linux-stopped.service", files["stopped"], "inactive")
    sign_ins = member.home / ".config" / "chuggy" / "sign-ins"
    sign_ins.mkdir(parents=True)
    (sign_ins / "https%3A%2F%2Fchuggy.vteng.io").write_text(f"ory_rt_{SECRET}sign-in\n")
    (sign_ins / "https%3A%2F%2Fchuggy.vteng.io+access").write_text(json.dumps({"accessToken": f"{SECRET}access"}))
    (sign_ins / "https%3A%2F%2Fapp.chug.gy").write_text(f"ory_rt_{SECRET}new\n")
    config = member.home / ".config" / "chuggy-linux"
    config.mkdir(parents=True)
    (config / "runner.json").write_text(json.dumps({"chat": {"image": "chuggy-registry.vteng.io/chat:1"}}))
    return member, files


def cases():
    case = "linux dry run"
    member, files = linux_member(case)
    before = snapshot(*files.values())
    status, output = member.run()
    if status != 0:
        report(case, f"exited {status}:\n{output}")
    if snapshot(*files.values()) != before:
        report(case, "it changed a file")
    if member.log():
        report(case, f"it restarted or checked something: {member.log()}")
    for name, wanted in (
        ("running.json", "would switch tokenUrl, audience, planeUrl, registryHost to chug.gy"),
        ("chat.chat.host.json", "ends the chat sessions it is running"),
        ("done.json", "already on chug.gy"),
        ("stopped.json", "(inactive)"),
        ("odd.json", 'left as it is, since planeUrl is "https://chuggy-pool.vteng.io"'),
        ("raw.json", "left as it is, since it is not JSON"),
    ):
        if wanted not in line_for(output, name):
            report(case, f"{name}'s line lacks `{wanted}`:\n{output}")
    if "which --apply restarts" in line_for(output, "stopped.json"):
        report(case, f"it would restart a stopped unit:\n{output}")
    for wanted in ("a sign-in for https://chuggy.vteng.io", "runner.json names vteng.io at chat.image: chuggy-registry.vteng.io"):
        if wanted not in output:
            report(case, f"it does not say `{wanted}`:\n{output}")
    if "a sign-in for https://app.chug.gy" in output:
        report(case, f"it names chug.gy's sign-in:\n{output}")

    case = "linux apply"
    member, files = linux_member(case)
    before = snapshot(*files.values())
    status, output = member.run("--apply")
    if status != 1:
        report(case, f"exited {status}, not 1 for the two files left as they are:\n{output}")
    for name in ("running", "chat", "stopped"):
        switched_as_wanted(case, files[name], before[files[name]])
    for name in ("done", "odd", "raw"):
        if files[name].read_bytes() != before[files[name]]:
            report(case, f"it changed {files[name].name}")
    restarts = sorted(line for line in member.log() if line.startswith("systemctl"))
    if restarts != ["systemctl restart chuggy-linux-chat.chat.host.service", "systemctl restart chuggy-linux-running.service"]:
        report(case, f"it restarted {restarts}, not the running and the failed unit")
    doctors = sorted(line.split()[2].rsplit("/", 1)[1] for line in member.log() if line.startswith("doctor"))
    if doctors != ["chat.chat.host.json", "done.json", "running.json", "stopped.json"]:
        report(case, f"its doctors checked {doctors}")
    if any(f" {member.cli} " not in line for line in member.log() if line.startswith("doctor")):
        report(case, f"a doctor was not the unit's own: {member.log()}")
    for name, wanted in (
        ("running.json", f"restarted, running; check: {ANSWERED}"),
        ("chat.chat.host.json", f"restarted, running; check: {ANSWERED}"),
        ("done.json", f"already on chug.gy; service chuggy-linux-done.service active, not restarted; check: {ANSWERED}"),
        ("stopped.json", "left inactive: it uses chug.gy when next started"),
    ):
        if wanted not in line_for(output, name):
            report(case, f"{name}'s line lacks `{wanted}`:\n{output}")
    if list(files["running"].parent.glob(".*")):
        report(case, f"it left {list(files['running'].parent.glob('.*'))}")
    status, output = member.run("--apply")
    if status != 1 or len([line for line in member.log() if line.startswith("systemctl")]) != 2:
        report(case, f"a second run restarted something, or did not exit 1:\n{output}")
    for name in ("running.json", "chat.chat.host.json", "stopped.json"):
        if "already on chug.gy" not in line_for(output, name):
            report(case, f"a second run does not find {name} already on chug.gy:\n{output}")

    case = "linux xdg, legacy unit, failures"
    member = Home(case)
    xdg = member.root / "xdg"
    pools = xdg / "chuggy" / "pools"
    ignored = member.pool(member.home / ".config" / "chuggy" / "pools", "ignored.json")
    legacy = member.pool(pools, "legacy.json")
    member.unit("chuggy-linux.service", legacy, "active")
    unserved = member.pool(pools, "unserved.json", tenant="broken")
    falls = member.pool(pools, "falls.json")
    member.unit("chuggy-linux-falls.service", falls, "active", after_restart="failed")
    before = snapshot(ignored, legacy, unserved, falls)
    status, output = member.run("--apply", env={"XDG_CONFIG_HOME": str(xdg)})
    if status != 1:
        report(case, f"exited {status}, not 1:\n{output}")
    if ignored.read_bytes() != before[ignored] or "ignored.json" in output:
        report(case, f"it read ~/.config's pools with XDG_CONFIG_HOME set:\n{output}")
    for path in (legacy, unserved, falls):
        switched_as_wanted(case, path, before[path])
    restarts = sorted(line for line in member.log() if line.startswith("systemctl"))
    if restarts != ["systemctl restart chuggy-linux-falls.service", "systemctl restart chuggy-linux.service"]:
        report(case, f"it restarted {restarts}")
    for name, wanted in (
        ("legacy.json", f"service chuggy-linux.service restarted, running; check: {ANSWERED}"),
        ("falls.json", "restarted, then failed: see journalctl --user -u chuggy-linux-falls.service"),
        ("unserved.json", "no service of the runner's serves it: start it as you do; check: FAILED"),
    ):
        if wanted not in line_for(output, name):
            report(case, f"{name}'s line lacks `{wanted}`:\n{output}")
    if "the issuer refused client client-" not in output or "<client secret>" not in output:
        report(case, f"the failed doctor's output is not shown with its secret taken out:\n{output}")
    if not any(f" {member.cli} " in line and "unserved.json" in line for line in member.log()):
        report(case, f"the unserved file was not checked with chuggy-linux on PATH: {member.log()}")

    case = "mac apply"
    member = Home(case)
    pools = member.home / ".config" / "chuggy" / "pools"
    desktop = member.pool(pools, "desktop.json")
    background = member.pool(pools, "background.chat.host.json", kind="ChatHost")
    ssh_only = member.pool(pools, "ssh-only.json")
    unloaded = member.pool(pools, "unloaded.json")
    labels = {
        "desktop": member.agent(desktop, background=False, loaded_in="gui"),
        "background": member.agent(background, background=True, loaded_in="user"),
        "ssh-only": member.agent(ssh_only, background=False, loaded_in="user"),
        "unloaded": member.agent(unloaded, background=False),
    }
    xdg = member.root / "xdg"
    ignored = member.pool(xdg / "chuggy" / "pools", "ignored.json")
    before = snapshot(desktop, background, ssh_only, unloaded, ignored)
    status, output = member.run("--apply", env={"CHUGGY_SWITCH_PLATFORM": "darwin", "XDG_CONFIG_HOME": str(xdg)})
    if status != 0:
        report(case, f"exited {status}:\n{output}")
    for path in (desktop, background, ssh_only, unloaded):
        switched_as_wanted(case, path, before[path])
    if ignored.read_bytes() != before[ignored]:
        report(case, "it read XDG_CONFIG_HOME on a Mac")
    kicks = sorted(line for line in member.log() if line.startswith("launchctl"))
    wanted = sorted([
        f"launchctl kickstart gui/{UID}/{labels['desktop']}",
        f"launchctl kickstart user/{UID}/{labels['background']}",
        f"launchctl kickstart user/{UID}/{labels['ssh-only']}",
    ])
    if kicks != wanted:
        report(case, f"it kickstarted {kicks}, not {wanted}")
    if "not loaded: it uses chug.gy when next loaded" not in line_for(output, "unloaded.json"):
        report(case, f"the unloaded agent's line does not say so:\n{output}")
    if any(f" {member.cli} " not in line for line in member.log() if line.startswith("doctor")) \
            or len([line for line in member.log() if line.startswith("doctor")]) != 4:
        report(case, f"its doctors were not the plists' own, one a file: {member.log()}")


WORK.mkdir(parents=True, exist_ok=True)
cases()
if FAILURES:
    sys.exit(1)
print("cutover members: switch, restart, check and say nothing secret held")
