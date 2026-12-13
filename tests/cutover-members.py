#!/usr/bin/env python3
"""Run cutover/members/switch-to-chug-gy.mjs as a member runs it, against a
home this makes and stand-ins for systemctl, launchctl, ps and the runner's
CLI.

    cutover-members.py <node> <switch-to-chug-gy.mjs> <work directory>

WHAT IS STOOD IN FOR. Each service is a record in a state file: its pool
file, its state, its process's id and start, and the registry it read from its
pool file when it last started, which is what a chat host's status names. The
stand-ins answer from it: `systemctl --user list-unit-files`, `show` and
`restart`, and `launchctl print` and `kickstart -k`; a restart starts a new
process, now, reading the file as it is then. `ps -o lstart=` gives a
process's start as procps and BSD print it. The runner's CLI answers `doctor
--pool` with the poll line for a personal runner's file and none for a chat
host's, as chuggy-darwin's chat doctor prints none; and `status --pool` with
the image its running service names, or `none yet`. A tenant named `broken`
gets a doctor that prints the pool's client secret and no poll line. The
Mac's path is run on Linux by CHUGGY_SWITCH_PLATFORM, the one seam the script
has.

THE CASES:

- a dry run changes no byte, restarts nothing and checks nothing; it names
  what each file would change and which service would restart and why, a
  file it would leave for a value naming vteng.io in another way, one that is
  not JSON, another site's pool, a sign-in for chuggy.vteng.io and runner.json
  naming vteng.io;
- `--apply` switches exactly the four keys, or three where `registryHost` is
  absent, keeping every other key, their order and the mode, under a umask
  that would narrow it, and through a symlink to its target; restarts a
  service running a file it switched, a failed one, and one running a file
  already switched that it started before, and no other; leaves a stopped
  one stopped; finds a file outside the pools directory by the service that
  runs it, as systemd runs it where a drop-in overrides the unit file, and
  passes over a template unit; checks a personal runner by its doctor and a
  chat host by its status; exits 1 for the files it leaves; and a second run
  restarts nothing;
- on Linux it reads $XDG_CONFIG_HOME's pools where that is set, restarts the
  unit 0.1 wrote, and says so of a unit that comes back failed, a file no
  service runs, and a doctor that does not see the poll, whose output it
  prints without the client secret;
- a systemd or launchd it cannot ask, and no pool file at all, each end in
  "needs Geoff" and exit 1, never "Done";
- on a Mac it kickstarts an agent in each domain it is loaded in, `gui/<uid>`
  or `user/<uid>`, whichever session its plist was written for, one loaded
  and not running too, and none loaded nowhere; does not read
  $XDG_CONFIG_HOME; and fails a chat host whose running service still names
  vteng.io's registry;
- no case's output holds a client secret, a sign-in's contents, or a file
  that is not JSON.
"""

import fnmatch
import json
import os
import shutil
import stat
import subprocess
import sys
import time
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


# The stand-ins share these, each run as its own process.
COMMON = """
import json, os, sys, time
PATH = os.environ["SHIM_STATE"]
def load():
    return json.load(open(PATH))
def save(state):
    json.dump(state, open(PATH, "w"))
def log(line):
    open(os.environ["SHIM_LOG"], "a").write(line + "\\n")
def registry_of(pool_file):
    try:
        return json.load(open(pool_file)).get("registryHost", "chuggy-registry.vteng.io")
    except Exception:
        return None
def started(state, record):
    record["Pid"] = max([r.get("Pid", 100) for r in list(state["units"].values()) + list(state["agents"].values())] + [100]) + 1
    record["Started"] = time.time()
    record["Heard"] = record.get("HeardAfterRestart") or registry_of(record["Pool"])
"""

SYSTEMCTL = COMMON + """
state = load()
argv = sys.argv[1:]
if state.get("nobus"):
    print("Failed to connect to user scope bus via local transport: No such file or directory", file=sys.stderr)
    sys.exit(1)
if argv[:1] != ["--user"]:
    sys.exit(1)
units = state["units"]
if argv[1] == "list-unit-files":
    names = sorted(name for name in units if fnmatch.fnmatch(name, argv[-1]))
    for name in names:
        print(f"{name} enabled enabled")
    sys.exit(0 if names else 1)
if argv[1] == "show":
    if argv[2].endswith("@.service"):
        print(f"Failed to get properties: Unit name {argv[2]} is neither a valid invocation ID nor unit name.", file=sys.stderr)
        sys.exit(1)
    unit = units.get(argv[2])
    if unit is None:
        print("LoadState=not-found\\nActiveState=inactive\\nSubState=dead\\nMainPID=0\\nFragmentPath=\\nExecStart=")
        sys.exit(0)
    running = unit["ActiveState"] == "active"
    print(f"LoadState=loaded\\nActiveState={unit['ActiveState']}\\nSubState={'running' if running else 'dead'}")
    print(f"MainPID={unit.get('Pid', 0) if running else 0}\\nFragmentPath={unit['FragmentPath']}")
    print(f"ExecStart={{ path=x ; argv[]={unit.get('Expanded', '')} ; ignore_errors=no }}")
    sys.exit(0)
if argv[1] == "restart":
    log(f"systemctl restart {argv[2]}")
    unit = units[argv[2]]
    unit["ActiveState"] = unit.get("AfterRestart", "active")
    started(state, unit)
    save(state)
    sys.exit(0)
sys.exit(1)
"""

LAUNCHCTL = COMMON + """
state = load()
argv = sys.argv[1:]
if argv[0] == "print" and argv[1] == f"user/{os.getuid()}":
    sys.exit(1 if state.get("nolaunchd") else 0)
def agent_of(target):
    domain, uid, label = target.split("/", 2)
    agent = state["agents"].get(label)
    if agent is None or agent.get("Domain") != domain or uid != str(os.getuid()):
        return None
    return agent
if argv[0] == "print":
    agent = agent_of(argv[1])
    if agent is None:
        print("Could not find service in domain for port", file=sys.stderr)
        sys.exit(113)
    lines = [f"{argv[1]} = {{", f"\\tstate = {agent['State']}"]
    if agent["State"] == "running":
        lines.append(f"\\tpid = {agent['Pid']}")
    print("\\n".join(lines + ["}"]))
    sys.exit(0)
if argv[:2] == ["kickstart", "-k"]:
    log(f"launchctl kickstart {argv[2]}")
    agent = agent_of(argv[2])
    if agent is None:
        sys.exit(113)
    agent["State"] = "running"
    started(state, agent)
    save(state)
    sys.exit(0)
sys.exit(1)
"""

PS = COMMON + """
state = load()
argv = sys.argv[1:]
if argv[:3] != ["-o", "lstart=", "-p"]:
    sys.exit(1)
for record in list(state["units"].values()) + list(state["agents"].values()):
    if str(record.get("Pid")) == argv[3] and "Started" in record:
        print(time.strftime("%a %b %e %H:%M:%S %Y", time.localtime(record["Started"])))
        sys.exit(0)
sys.exit(1)
"""

CLI = """import { appendFileSync, readFileSync, realpathSync } from "node:fs";
const [command, flag, file] = process.argv.slice(2);
appendFileSync(process.env.SHIM_LOG, `${command} ${process.argv[1]} ${file}\\n`);
if (flag !== "--pool") process.exit(64);
const pool = JSON.parse(readFileSync(file, "utf8"));
if (command === "doctor") {
  if (pool.tenant === "broken") {
    console.log(`  fail  pool token: the issuer refused client ${pool.clientId} with ${pool.clientSecret}`);
    process.exit(1);
  }
  if (pool.kind === "ChatHost") {
    console.log("  ok    engine: docker answered");
    process.exit(0);
  }
  console.log(`  ok    pool token: issued by ${pool.tokenUrl}`);
  console.log(`  ok    plane: ${pool.planeUrl} answered a poll`);
  process.exit(0);
}
if (command === "status") {
  const state = JSON.parse(readFileSync(process.env.SHIM_STATE, "utf8"));
  const real = realpathSync(file);
  const running = [...Object.values(state.units), ...Object.values(state.agents)].find(
    (record) => realpathSync(record.Pool) === real && (record.ActiveState === "active" || record.State === "running"),
  );
  if (running === undefined) {
    console.log("service: not running");
    process.exit(0);
  }
  console.log("service: running");
  console.log("supervisor: ready");
  console.log(`image: chuggy names ${running.Heard ? `${running.Heard}/chuggy/chat@sha256:${"a".repeat(64)}` : "none yet"}`);
  process.exit(0);
}
process.exit(64);
"""


class Home:
    """A member's home, the stand-ins on PATH, and their state and log."""

    def __init__(self, case):
        self.case = case
        self.root = WORK / case.replace(" ", "-").replace(",", "")
        shutil.rmtree(self.root, ignore_errors=True)
        self.home = self.root / "home"
        self.bin = self.root / "bin"
        self.bin.mkdir(parents=True)
        self.home.mkdir()
        self.pools = self.home / ".config" / "chuggy" / "pools"
        self.state_file = self.root / "state.json"
        self.log_file = self.root / "log"
        self.log_file.write_text("")
        self.state = {"units": {}, "agents": {}}
        self.cli = self.root / "cli.mjs"
        self.cli.write_text(CLI)
        for name, text in (("systemctl", SYSTEMCTL), ("launchctl", LAUNCHCTL), ("ps", PS)):
            shim = self.bin / name
            shim.write_text(f"#!{sys.executable}\nimport fnmatch\n{text}")
            shim.chmod(0o755)
        for name in ("chuggy-linux", "chuggy-darwin"):
            on_path = self.bin / name
            on_path.write_text(f'#!/bin/sh\nexec {NODE} {self.cli} "$@"\n')
            on_path.chmod(0o755)
        self.secrets = 0

    def pool(self, name, kind="Personal", tenant="vteng", values=None, directory=None, drop=(), mode=0o600):
        self.secrets += 1
        pool = {
            "tenant": tenant,
            "kind": kind,
            "owner": f"21:https://auth.vteng.io{tenant}-{self.secrets}",
            "capabilities": ["Work"],
            **(values if values is not None else OLD),
            "clientId": f"client-{self.secrets}",
            "clientSecret": f"{SECRET}{self.secrets}",
            "host": True,
        }
        for key in drop:
            del pool[key]
        directory = directory or self.pools
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / name
        path.write_text(json.dumps(pool, indent=2) + "\n")
        path.chmod(mode)
        os.utime(path, (time.time() - 1000, time.time() - 1000))
        return path

    def _process(self, pool_file, running, fresh, heard):
        mtime = pool_file.stat().st_mtime if pool_file.exists() else time.time()
        record = {"Pool": str(pool_file)}
        if running:
            record["Pid"] = 100 + len(self.state["units"]) + len(self.state["agents"]) + 1
            record["Started"] = mtime + 100 if fresh else mtime - 100
            record["Heard"] = heard
        return record

    def unit(self, name, pool_file, state, fresh=False, heard=None, after_restart=None, quoted=True, fragment_pool=None):
        """A unit running `pool_file`; its file's own ExecStart names
        `fragment_pool` where a drop-in overrides it."""
        units = self.home / ".config" / "systemd" / "user"
        units.mkdir(parents=True, exist_ok=True)
        fragment = units / name
        argv = [str(NODE), str(self.cli), "run", "--pool", str(pool_file)]
        written = argv[:4] + [str(fragment_pool or pool_file)]
        fragment.write_text(
            "[Service]\n"
            + ("ExecStart=" + " ".join(f'"{each}"' for each in written) if quoted else "ExecStart=%h/unquoted") + "\n"
        )
        record = self._process(pool_file, state == "active", fresh, heard)
        record.update({"ActiveState": state, "FragmentPath": str(fragment), "Expanded": " ".join(argv)})
        if after_restart:
            record["AfterRestart"] = after_restart
        self.state["units"][name] = record

    def agent(self, pool_file, background, domain=None, state="running", fresh=False, heard=None, heard_after=None):
        label = f"chuggy-darwin.{pool_file.name.removesuffix('.json')}"
        agents = self.home / "Library" / "LaunchAgents"
        agents.mkdir(parents=True, exist_ok=True)
        session = "  <key>LimitLoadToSessionType</key>\n  <string>Background</string>\n" if background else ""
        (agents / f"{label}.plist").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0">\n<dict>\n'
            f"  <key>Label</key>\n  <string>{label}</string>\n"
            "  <key>ProgramArguments</key>\n  <array>\n"
            f"    <string>{NODE}</string>\n    <string>{self.cli}</string>\n"
            f"    <string>run</string>\n    <string>--pool</string>\n    <string>{pool_file}</string>\n"
            f"  </array>\n{session}</dict>\n</plist>\n"
        )
        record = self._process(pool_file, domain is not None and state == "running", fresh, heard)
        record.update({"Domain": domain, "State": state})
        if heard_after:
            record["HeardAfterRestart"] = heard_after
        self.state["agents"][label] = record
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
            timeout=600,
        )
        self.state = json.loads(self.state_file.read_text())
        output = completed.stdout + completed.stderr
        if SECRET in output or "ory_rt_" in output:
            report(self.case, f"its output holds a credential:\n{output}")
        return completed.returncode, output

    def log(self, kind=None):
        lines = self.log_file.read_text().splitlines()
        return [line for line in lines if kind is None or line.startswith(kind)]


def snapshot(*paths):
    return {path: path.read_bytes() for path in paths}


def summary_line(output, name):
    """The summary's line for a file: the summary is what is sent to Geoff."""
    summary = output.split("---- send Geoff everything from here down ----", 1)[-1]
    found = [line for line in summary.splitlines() if name in line and line.startswith("- ")]
    return found[0] if found else ""


def wants(case, output, name, *texts):
    line = summary_line(output, name)
    for text in texts:
        if text not in line:
            report(case, f"{name}'s line lacks `{text}`:\n{line or output}")


def switched_as_wanted(case, path, before, keys=tuple(NEW), mode=0o600):
    old = json.loads(before)
    new = json.loads(path.read_text())
    wanted = {key: NEW[key] if key in keys and key in old else value for key, value in old.items()}
    if new != wanted or list(new) != list(old):
        report(case, f"{path.name} is {new}, not {wanted}")
    if stat.S_IMODE(path.stat().st_mode) != mode:
        report(case, f"{path.name} is mode {oct(stat.S_IMODE(path.stat().st_mode))}, not {oct(mode)}")


def restarted(member):
    return sorted(line.split(" ", 2)[2] for line in member.log("systemctl") + member.log("launchctl"))


def linux_member(case):
    member = Home(case)
    f = {
        "running": member.pool("running.json"),
        "chat": member.pool("chat.chat.host.json", kind="ChatHost"),
        "done": member.pool("done.json", values=NEW),
        "missed": member.pool("missed.json", values=NEW),
        "missed-chat": member.pool("missed-chat.chat.host.json", kind="ChatHost", values=NEW),
        "stopped": member.pool("stopped.json"),
        "no-registry": member.pool("no-registry.json", drop=("registryHost",)),
        "odd": member.pool("odd.json", values={**OLD, "planeUrl": "https://chuggy-pool.vteng.io"}),
        "other-site": member.pool("other-site.json", values={key: "http://localhost:8080/" for key in OLD}),
        "elsewhere": member.pool("elsewhere.json", directory=member.home / "elsewhere"),
        "target": member.pool("target.json", directory=member.home / "real"),
        "group": member.pool("group.json", mode=0o640),
        "dropin": member.pool("dropin.json"),
    }
    f["link"] = member.pools / "link.json"
    f["link"].symlink_to(f["target"])
    f["raw"] = member.pools / "raw.json"
    f["raw"].write_text(f"ory_rt_{SECRET}raw\n")
    member.unit("chuggy-linux-running.service", f["running"], "active", heard="chuggy-registry.vteng.io")
    member.unit("chuggy-linux-chat.chat.host.service", f["chat"], "failed")
    member.unit("chuggy-linux-done.service", f["done"], "active", fresh=True)
    member.unit("chuggy-linux-missed.service", f["missed"], "active")
    member.unit("chuggy-linux-missed-chat.chat.host.service", f["missed-chat"], "active", heard="chuggy-registry.vteng.io")
    member.unit("chuggy-linux-stopped.service", f["stopped"], "inactive")
    member.unit("chuggy-linux-no-registry.service", f["no-registry"], "active")
    member.unit("chuggy-linux-elsewhere.service", f["elsewhere"], "active", quoted=False)
    member.unit("chuggy-linux-link.service", f["link"], "active")
    member.unit("chuggy-linux-group.service", f["group"], "active")
    member.unit("chuggy-linux-dropin.service", f["dropin"], "active", fragment_pool=member.home / "overridden.json")
    member.state["units"]["chuggy-linux@.service"] = {"Pool": str(f["running"]), "ActiveState": "inactive", "FragmentPath": ""}
    sign_ins = member.home / ".config" / "chuggy" / "sign-ins"
    sign_ins.mkdir(parents=True)
    (sign_ins / "https%3A%2F%2Fchuggy.vteng.io").write_text(f"ory_rt_{SECRET}sign-in\n")
    (sign_ins / "https%3A%2F%2Fchuggy.vteng.io+access").write_text(json.dumps({"accessToken": f"{SECRET}access"}))
    (sign_ins / "https%3A%2F%2Fapp.chug.gy").write_text(f"ory_rt_{SECRET}new\n")
    config = member.home / ".config" / "chuggy-linux"
    config.mkdir(parents=True)
    (config / "runner.json").write_text(json.dumps({"chat": {"image": "chuggy-registry.vteng.io/chat:1"}}))
    return member, f


def cases():
    case = "linux dry run"
    member, f = linux_member(case)
    files = [path for name, path in f.items() if name != "link"]
    before = snapshot(*files)
    status, output = member.run()
    if status != 0:
        report(case, f"exited {status}:\n{output}")
    if snapshot(*files) != before or not f["link"].is_symlink():
        report(case, "it changed a file")
    if member.log():
        report(case, f"it restarted or checked something: {member.log()}")
    wants(case, output, "running.json", "would switch tokenUrl, audience, planeUrl, registryHost to chug.gy",
          "would restart chuggy-linux-running.service (running), since it runs the file this switched")
    wants(case, output, "chat.chat.host.json", "since it is failed, which ends the chat sessions it is running")
    wants(case, output, "done.json", "already on chug.gy; chuggy-linux-done.service is running, left so")
    wants(case, output, "missed.json", "already on chug.gy; would restart chuggy-linux-missed.service (running), since it started before its file was switched")
    wants(case, output, "stopped.json", "chuggy-linux-stopped.service is stopped, left so")
    wants(case, output, "no-registry.json", "would switch tokenUrl, audience, planeUrl to chug.gy;")
    wants(case, output, "odd.json", 'left as it is, since planeUrl is "https://chuggy-pool.vteng.io"')
    wants(case, output, "other-site.json", "names neither vteng.io nor chug.gy (another site's pool), left alone")
    wants(case, output, "raw.json", "left as it is, since it is not JSON")
    wants(case, output, "elsewhere.json", "would switch")
    wants(case, output, "link.json", "would switch")
    for text in (
        "https%3A%2F%2Fchuggy.vteng.io is a sign-in for https://chuggy.vteng.io",
        "runner.json names vteng.io at chat.image: chuggy-registry.vteng.io",
        "Nothing was changed. 2 of these needs Geoff",
    ):
        if text not in output:
            report(case, f"it does not say `{text}`:\n{output}")
    if "sign-in for https://app.chug.gy" in output:
        report(case, f"it names chug.gy's sign-in:\n{output}")

    case = "linux apply"
    member, f = linux_member(case)
    files = [path for name, path in f.items() if name != "link"]
    before = snapshot(*files)
    status, output = member.run("--apply")
    if status != 1 or "2 of these needs Geoff." not in output:
        report(case, f"exited {status}, not 1 for the two files left as they are:\n{output}")
    for name in ("running", "chat", "stopped", "elsewhere", "target"):
        switched_as_wanted(case, f[name], before[f[name]])
    switched_as_wanted(case, f["no-registry"], before[f["no-registry"]], keys=("tokenUrl", "audience", "planeUrl"))
    switched_as_wanted(case, f["group"], before[f["group"]], mode=0o640)
    switched_as_wanted(case, f["dropin"], before[f["dropin"]])
    if not f["link"].is_symlink():
        report(case, "the symlinked pool file is no longer a symlink")
    for name in ("done", "missed", "missed-chat", "odd", "raw", "other-site"):
        if f[name].read_bytes() != before[f[name]]:
            report(case, f"it changed {f[name].name}")
    wanted = sorted(f"chuggy-linux-{name}.service" for name in (
        "running", "chat.chat.host", "missed", "missed-chat.chat.host", "no-registry", "elsewhere", "link", "group", "dropin"))
    if restarted(member) != wanted:
        report(case, f"it restarted {restarted(member)}, not {wanted}")
    checks = sorted((line.split()[0], Path(line.split()[2]).name) for line in member.log("doctor") + member.log("status"))
    wanted_checks = sorted([("doctor", name) for name in (
        "running.json", "done.json", "missed.json", "stopped.json", "no-registry.json", "elsewhere.json", "link.json",
        "group.json", "dropin.json")]
        + [("status", "chat.chat.host.json"), ("status", "missed-chat.chat.host.json")])
    if checks != wanted_checks:
        report(case, f"it checked {checks}, not {wanted_checks}")
    if any(f" {member.cli} " not in line for line in member.log("doctor") + member.log("status")):
        report(case, f"a check was not by the CLI its service runs: {member.log()}")
    wants(case, output, "running.json", "switched tokenUrl, audience, planeUrl, registryHost",
          "restarted, running", f"check: {ANSWERED}")
    wants(case, output, "chat.chat.host.json", "restarted, running",
          "check: its service runs on chug.gy: chuggy names its image at registry.chug.gy")
    wants(case, output, "missed-chat.chat.host.json", "already on chug.gy", "restarted, running",
          "check: its service runs on chug.gy")
    wants(case, output, "done.json", "already on chug.gy; chuggy-linux-done.service running, not restarted", f"check: {ANSWERED}")
    wants(case, output, "stopped.json", "chuggy-linux-stopped.service stopped, not restarted", f"check: {ANSWERED}")
    if list(member.pools.glob(".*")) or list((member.home / "real").glob(".*")):
        report(case, "it left a temporary file")
    status, output = member.run("--apply")
    if status != 1 or len(member.log("systemctl")) != len(wanted):
        report(case, f"a second run restarted something, or did not exit 1:\n{output}")
    for name in ("running.json", "chat.chat.host.json", "missed.json", "link.json"):
        wants(case, output, name, "already on chug.gy", "running, not restarted")

    case = "linux xdg legacy failures"
    member = Home(case)
    xdg = member.root / "xdg"
    pools = xdg / "chuggy" / "pools"
    ignored = member.pool("ignored.json")
    legacy = member.pool("legacy.json", directory=pools)
    member.unit("chuggy-linux.service", legacy, "active")
    unserved = member.pool("unserved.json", tenant="broken", directory=pools)
    falls = member.pool("falls.json", directory=pools)
    member.unit("chuggy-linux-falls.service", falls, "active", after_restart="failed")
    before = snapshot(ignored, legacy, unserved, falls)
    status, output = member.run("--apply", env={"XDG_CONFIG_HOME": str(xdg)})
    if status != 1:
        report(case, f"exited {status}, not 1:\n{output}")
    if ignored.read_bytes() != before[ignored] or "ignored.json" in output:
        report(case, f"it read ~/.config's pools with XDG_CONFIG_HOME set:\n{output}")
    for path in (legacy, unserved, falls):
        switched_as_wanted(case, path, before[path])
    if restarted(member) != ["chuggy-linux-falls.service", "chuggy-linux.service"]:
        report(case, f"it restarted {restarted(member)}")
    wants(case, output, "legacy.json", "chuggy-linux.service restarted, running", f"check: {ANSWERED}")
    wants(case, output, "falls.json", "restarted, then failed: see journalctl --user -u chuggy-linux-falls.service")
    wants(case, output, "unserved.json", "no service of the runner's runs it", "check: FAILED, its doctor did not say")
    if "the issuer refused client client-" not in output or "<client secret>" not in output:
        report(case, f"the failed doctor's output is not shown with its secret taken out:\n{output}")

    case = "systemd unreachable"
    member = Home(case)
    alone = member.pool("alone.json")
    member.unit("chuggy-linux-alone.service", alone, "active")
    member.state["nobus"] = True
    status, output = member.run("--apply")
    if status != 1 or "Done" in output or "the runner's services could not be read" not in output \
            or "Failed to connect to user scope bus" not in output:
        report(case, f"an unreachable systemd did not end in needing Geoff:\n{output}")

    case = "no pool files"
    member = Home(case)
    status, output = member.run("--apply")
    if status != 1 or "Done" in output or "no pool file and no service of the runner's for " not in output:
        report(case, f"no pool file did not end in needing Geoff:\n{output}")

    case = "mac apply"
    member = Home(case)
    desktop = member.pool("desktop.json")
    background = member.pool("background.chat.host.json", kind="ChatHost")
    ssh_only = member.pool("ssh-only.json")
    unloaded = member.pool("unloaded.json")
    idle = member.pool("idle.json", values=NEW)
    both = member.pool("both.json")
    labels = {
        "desktop": member.agent(desktop, background=False, domain="gui", heard="x"),
        "background": member.agent(background, background=True, domain="user", heard="chuggy-registry.vteng.io"),
        "ssh-only": member.agent(ssh_only, background=False, domain="user"),
        "unloaded": member.agent(unloaded, background=False),
        "idle": member.agent(idle, background=False, domain="gui", state="not running"),
        "both": member.agent(both, background=True, domain="gui"),
    }
    xdg = member.root / "xdg"
    ignored = member.pool("ignored.json", directory=xdg / "chuggy" / "pools")
    before = snapshot(desktop, background, ssh_only, unloaded, idle, both, ignored)
    status, output = member.run("--apply", env={"CHUGGY_SWITCH_PLATFORM": "darwin", "XDG_CONFIG_HOME": str(xdg)})
    if status != 0 or "Done: every pool here is on chug.gy" not in output:
        report(case, f"exited {status}:\n{output}")
    for path in (desktop, background, ssh_only, unloaded, both):
        switched_as_wanted(case, path, before[path])
    if ignored.read_bytes() != before[ignored] or idle.read_bytes() != before[idle]:
        report(case, "it read XDG_CONFIG_HOME on a Mac, or changed a file already switched")
    wanted = sorted([
        f"gui/{UID}/{labels['desktop']}",
        f"user/{UID}/{labels['background']}",
        f"user/{UID}/{labels['ssh-only']}",
        f"gui/{UID}/{labels['idle']}",
        f"gui/{UID}/{labels['both']}",
    ])
    if restarted(member) != wanted:
        report(case, f"it kickstarted {restarted(member)}, not {wanted}")
    wants(case, output, "background.chat.host.json", "restarted, running", "check: its service runs on chug.gy")
    wants(case, output, "idle.json", "restarted, running")
    wants(case, output, "unloaded.json", "not loaded, not restarted")
    if len(member.log("doctor")) != 5 or len(member.log("status")) != 1:
        report(case, f"it did not check five runners by doctor and the chat host by status: {member.log()}")

    case = "mac chat host still on vteng.io"
    member = Home(case)
    chat = member.pool("stuck.chat.host.json", kind="ChatHost")
    member.agent(chat, background=True, domain="user", heard="chuggy-registry.vteng.io",
                 heard_after="chuggy-registry.vteng.io")
    status, output = member.run("--apply", env={"CHUGGY_SWITCH_PLATFORM": "darwin"})
    if status != 1:
        report(case, f"exited {status}, not 1:\n{output}")
    wants(case, output, "stuck.chat.host.json", "check: FAILED, its running service is still on vteng.io")

    case = "launchd unreachable"
    member = Home(case)
    alone = member.pool("alone.json")
    member.agent(alone, background=False, domain="gui")
    member.state["nolaunchd"] = True
    status, output = member.run("--apply", env={"CHUGGY_SWITCH_PLATFORM": "darwin"})
    if status != 1 or "Done" in output or "the runner's services could not be read" not in output:
        report(case, f"an unreachable launchd did not end in needing Geoff:\n{output}")


WORK.mkdir(parents=True, exist_ok=True)
# A member's umask, which a file's own mode is kept through.
os.umask(0o077)
cases()
if FAILURES:
    sys.exit(1)
print("cutover members: switch, restart, check and say nothing secret held")
