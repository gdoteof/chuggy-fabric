#!/usr/bin/env node
/**
 * Moves this machine's chuggy runners and chat hosts from chuggy's vteng.io
 * addresses to chug.gy, in place: each pool file keeps its credential, owner
 * and name, and the four keys naming chuggy's endpoints change. A machine
 * still on the vteng.io addresses after 2026-12-18 stops taking work.
 *
 *     node switch-to-chug-gy.mjs            says what it would do, changes nothing
 *     node switch-to-chug-gy.mjs --apply    switches, restarts, checks
 *
 * Run it as the user the runner runs as, with Node 18 or later.
 *
 * THE FILES are those in ~/.config/chuggy/pools (on Linux,
 * $XDG_CONFIG_HOME/chuggy/pools where that is set), and any other a runner's
 * service runs: each systemd user unit `chuggy-linux*.service`, or launchd
 * agent ~/Library/LaunchAgents/chuggy-darwin.*.plist, runs `run --pool
 * <file>`. A file changes only where each of the four keys holds its vteng.io
 * value or its chug.gy one (`registryHost` may be absent). A file naming
 * vteng.io in any other way is left as it is and named; one naming neither is
 * another site's, and left alone.
 *
 * THE SERVICES. A runner reads its pool file when it starts, so a service is
 * restarted where it is running a file this switched, or one switched after
 * it started; where it stopped on a failure; and, on a Mac, where it is
 * loaded and not running. One the member stopped is left stopped. A chat
 * host's restart ends the sessions it is running.
 *
 * A process's start is known to the second, so one that started in the
 * second its file was written is taken to have read it.
 *
 * THE CHECKS, of each file on chug.gy: a personal runner's by its runner's
 * `doctor --pool <file>`, which polls pool.chug.gy with a token from
 * auth.chug.gy; a chat host's by its running service's `status --pool
 * <file>`, since chuggy names a chat image under registry.chug.gy only to a
 * host that signed in with chug.gy's audience, or by its doctor where an
 * older runner's status does not say.
 *
 * Nothing it prints holds a credential: a pool file is never printed, a
 * sign-in file is never read, and a doctor's output is printed with the
 * pool's client secret taken out.
 */

import { spawnSync } from "node:child_process";
import {
  closeSync,
  existsSync,
  fchmodSync,
  fsyncSync,
  openSync,
  readFileSync,
  readdirSync,
  realpathSync,
  renameSync,
  rmSync,
  statSync,
  writeSync,
} from "node:fs";
import { homedir, hostname, userInfo } from "node:os";
import { basename, dirname, isAbsolute, join, resolve } from "node:path";

/** Each key that names an endpoint: its vteng.io value and its chug.gy one. */
const moves = {
  tokenUrl: ["https://auth.vteng.io/oauth2/token", "https://auth.chug.gy/oauth2/token"],
  audience: ["https://chuggy.vteng.io/api", "https://app.chug.gy/api"],
  planeUrl: ["https://chuggy-pool.vteng.io/", "https://pool.chug.gy/"],
  registryHost: ["chuggy-registry.vteng.io", "registry.chug.gy"],
};
/** A key a pool file may leave out. */
const optional = new Set(["registryHost"]);

/** What a doctor prints when chug.gy's pool plane answered its poll. */
const answered = `${moves.planeUrl[1]} answered a poll`;
const newRegistry = `${moves.registryHost[1]}/`;
const oldRegistry = `${moves.registryHost[0]}/`;

/** How long one doctor may take. */
const doctorMsMax = 180_000;
/** How long a restarted service has to come up, and then to stay up. */
const startMsMax = 20_000;
const settleMs = 3_000;
/** How long a chat host's service has to hear its image from chuggy. */
const heardMsMax = 90_000;

function fail(message) {
  console.error(`switch-to-chug-gy: ${message}`);
  process.exit(2);
}

if (Number(process.versions.node.split(".")[0]) < 18)
  fail(`this needs Node 18 or later, and this is ${process.version}: run it with the node the runner runs on`);

const args = process.argv.slice(2);
if (args.some((arg) => arg !== "--apply")) fail("usage: node switch-to-chug-gy.mjs [--apply]");
const apply = args.includes("--apply");

// The suite runs the Mac's path on Linux by naming the platform here.
const platform = process.env.CHUGGY_SWITCH_PLATFORM ?? process.platform;
if (platform !== "linux" && platform !== "darwin")
  fail(`chuggy's runners run on Linux and macOS, and this is ${platform}`);
const uid = process.getuid();
if (uid === 0)
  fail("run this as the user the runner runs as, not as root: the pool files and services are that user's");

const home = homedir();
const xdgConfig = process.env.XDG_CONFIG_HOME;
const configHome =
  platform === "linux" && xdgConfig !== undefined && isAbsolute(xdgConfig)
    ? xdgConfig
    : join(home, ".config");
const poolsDir = join(configHome, "chuggy", "pools");
const signInsDir = join(configHome, "chuggy", "sign-ins");
const runnerConfig =
  platform === "linux"
    ? join(configHome, "chuggy-linux", "runner.json")
    : join(home, "Library", "Application Support", "chuggy-darwin", "runner.json");
const agentsDir = join(home, "Library", "LaunchAgents");
let user;
try {
  user = userInfo().username;
} catch {
  user = process.env.USER ?? `uid ${uid}`;
}
const runnerBinary = platform === "linux" ? "chuggy-linux" : "chuggy-darwin";

function run(command, argv, options = {}) {
  const result = spawnSync(command, argv, { encoding: "utf8", ...options });
  return {
    status: result.status,
    stdout: result.stdout ?? "",
    stderr: result.stderr ?? "",
    error: result.error,
  };
}

function sleep(ms) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

function say(line) {
  console.log(line);
}

/** A name cut to its start and end where long. */
function shortName(name) {
  return name.length <= 48 ? name : `${name.slice(0, 26)}…${name.slice(-21)}`;
}

/** The path a file is known by: its real one where it exists. */
function canonical(path) {
  try {
    return realpathSync(path);
  } catch {
    return resolve(path);
  }
}

/** When a process started, in milliseconds, or nothing where it cannot be told. */
function processStartMs(pid) {
  if (!(pid > 0)) return undefined;
  const ps = run("ps", ["-o", "lstart=", "-p", String(pid)], { env: { ...process.env, LC_ALL: "C" } });
  const started = Date.parse(ps.stdout.trim().replace(/\s+/gu, " "));
  return ps.status === 0 && Number.isFinite(started) ? started : undefined;
}

/** The CLI a service runs its pool with, less `run --pool <file>`. */
function cliOf(argv) {
  const at = argv.indexOf("run");
  return at > 0 ? argv.slice(0, at) : [runnerBinary];
}

// --------------------------------------------------------------- systemd ---

/** A unit file's ExecStart, where chuggy-linux quoted every argument of it. */
function quotedExecStart(unitText) {
  const line = unitText.split("\n").find((each) => /^ExecStart=\s*"/u.test(each));
  if (line === undefined) return undefined;
  return [...line.matchAll(/"((?:[^"\\]|\\.)*)"/gu)].map(([, each]) =>
    each.replace(/\\(.)|%%|\$\$/gu, (escape, char) => char ?? escape[0]),
  );
}

function unitShown(unit) {
  const shown = run("systemctl", [
    "--user",
    "show",
    unit,
    "--property=LoadState,ActiveState,SubState,MainPID,FragmentPath,ExecStart",
  ]);
  if (shown.error || shown.status !== 0) return undefined;
  const properties = {};
  for (const line of shown.stdout.split("\n")) {
    const at = line.indexOf("=");
    if (at > 0 && !(line.slice(0, at) in properties)) properties[line.slice(0, at)] = line.slice(at + 1);
  }
  return properties;
}

function unitState(properties) {
  const { ActiveState: active, SubState: sub } = properties;
  if (active === "active" || active === "reloading") return "running";
  if (active === "failed" || sub === "auto-restart") return "failed";
  if (active === "inactive") return "stopped";
  if (active === "deactivating") return "stopping";
  return active ?? "unknown";
}

/** Each unit of chuggy-linux's, or why systemd could not be asked. */
function linuxServices() {
  const listed = run("systemctl", ["--user", "list-unit-files", "--no-legend", "--plain", "chuggy-linux*.service"]);
  if (listed.error) return { problem: `systemctl could not run (${listed.error.code ?? listed.error.message})` };
  if (listed.status !== 0) {
    if (listed.stderr.trim() !== "") return { problem: `systemd could not be asked: ${listed.stderr.trim()}` };
    return { services: [] };
  }
  const services = [];
  const units = listed.stdout.split("\n").map((line) => line.trim().split(/\s+/u)[0]).filter(Boolean);
  // A template runs nothing itself; chuggy-linux writes none.
  for (const unit of units.filter((name) => !name.endsWith("@.service"))) {
    const properties = unitShown(unit);
    if (properties === undefined) return { problem: `systemd could not be asked about ${unit}` };
    // systemd's own account, drop-ins and specifiers applied, split on spaces;
    // the unit file's quoted line where it says the same, since a path may
    // hold a space.
    const expanded = /argv\[\]=(.*?) ;/u.exec(properties.ExecStart ?? "")?.[1]?.trim();
    let quoted;
    try {
      quoted = quotedExecStart(readFileSync(properties.FragmentPath, "utf8"));
    } catch {
      // systemd's account stands alone.
    }
    const argv =
      quoted !== undefined && (expanded === undefined || expanded === quoted.join(" "))
        ? quoted
        : expanded === undefined
          ? []
          : expanded.split(/\s+/u);
    const pool = argv.indexOf("--pool");
    services.push({
      name: unit,
      pool: pool < 0 ? undefined : argv[pool + 1],
      cli: cliOf(argv),
      state: unitState(properties),
      pid: Number(properties.MainPID),
    });
  }
  return { services };
}

function linuxRestart(service) {
  const restarted = run("systemctl", ["--user", "restart", service.name]);
  if (restarted.error || restarted.status !== 0)
    return { ok: false, said: `did not restart: ${(restarted.stderr || restarted.stdout || String(restarted.error)).trim()}` };
  const deadline = Date.now() + startMsMax;
  let state = unitState(unitShown(service.name) ?? {});
  while (state !== "running" && Date.now() < deadline) {
    sleep(500);
    state = unitState(unitShown(service.name) ?? {});
  }
  if (state === "running") {
    sleep(settleMs);
    state = unitState(unitShown(service.name) ?? {});
  }
  return state === "running"
    ? { ok: true, said: "restarted, running" }
    : { ok: false, said: `restarted, then ${state}: see journalctl --user -u ${service.name}` };
}

// --------------------------------------------------------------- launchd ---

function xmlUnescaped(text) {
  return text
    .replaceAll("&lt;", "<")
    .replaceAll("&gt;", ">")
    .replaceAll("&quot;", '"')
    .replaceAll("&apos;", "'")
    .replaceAll("&amp;", "&");
}

/** What launchd says of a loaded agent, or nothing where it is not loaded there. */
function launchdPrinted(target) {
  const printed = run("launchctl", ["print", target]);
  if (printed.error || printed.status !== 0) return undefined;
  const state = /^\s*state = (.+)$/mu.exec(printed.stdout)?.[1]?.trim();
  const pid = Number(/^\s*pid = (\d+)$/mu.exec(printed.stdout)?.[1]);
  return { state: state === "running" ? "running" : "not running", pid };
}

/** Each agent of chuggy-darwin's, or why launchd could not be asked. */
function darwinServices() {
  let names = [];
  try {
    names = readdirSync(agentsDir).filter((name) => name.startsWith("chuggy-darwin.") && name.endsWith(".plist"));
  } catch {
    return { services: [] };
  }
  if (names.length === 0) return { services: [] };
  const domain = run("launchctl", ["print", `user/${uid}`]);
  if (domain.error) return { problem: `launchctl could not run (${domain.error.code ?? domain.error.message})` };
  if (domain.status !== 0) return { problem: `launchd could not be asked: ${(domain.stderr || domain.stdout).trim()}` };
  const services = [];
  for (const name of names.sort()) {
    const label = name.slice(0, -".plist".length);
    let text = "";
    try {
      text = readFileSync(join(agentsDir, name), "utf8");
    } catch {
      // An unreadable property list names no pool.
    }
    const array = /<key>ProgramArguments<\/key>\s*<array>([\s\S]*?)<\/array>/u.exec(text)?.[1] ?? "";
    const argv = [...array.matchAll(/<string>([^<]*)<\/string>/gu)].map(([, each]) => xmlUnescaped(each));
    const pool = argv.indexOf("--pool");
    // chuggy-darwin loads an agent in the user's desktop session's `gui`
    // domain, or, written for the background session, in their `user` one;
    // an agent loaded before its plist was written again may be in the
    // other, or in both, and each is restarted.
    const common = { pool: pool < 0 ? undefined : argv[pool + 1], cli: cliOf(argv) };
    let loaded = 0;
    for (const where of [`gui/${uid}`, `user/${uid}`]) {
      const printed = launchdPrinted(`${where}/${label}`);
      if (printed === undefined) continue;
      services.push({ name: `${where}/${label}`, ...printed, ...common });
      loaded++;
    }
    if (loaded === 0) services.push({ name: label, state: "not loaded", pid: NaN, ...common });
  }
  return { services };
}

function darwinRestart(service) {
  const kicked = run("launchctl", ["kickstart", "-k", service.name]);
  if (kicked.error || kicked.status !== 0)
    return { ok: false, said: `did not restart: ${(kicked.stderr || kicked.stdout || String(kicked.error)).trim()}` };
  const deadline = Date.now() + startMsMax;
  let state = launchdPrinted(service.name)?.state;
  while (state !== "running" && Date.now() < deadline) {
    sleep(500);
    state = launchdPrinted(service.name)?.state;
  }
  if (state === "running") {
    sleep(settleMs);
    state = launchdPrinted(service.name)?.state;
  }
  return state === "running"
    ? { ok: true, said: "restarted, running" }
    : { ok: false, said: `restarted, then ${state ?? "gone"}: see ~/Library/Logs/chuggy-darwin` };
}

// ------------------------------------------------------------- the files ---

/**
 * A pool file's object, or why it is not one. JSON.parse's own message quotes
 * the text, which holds the pool's credential, so it is not passed on.
 */
function readPool(file) {
  let text;
  try {
    text = readFileSync(file, "utf8");
  } catch (error) {
    return { problem: error.code === "ENOENT" ? "does not exist" : `cannot be read (${error.code ?? error.name})` };
  }
  try {
    const pool = JSON.parse(text);
    if (pool === null || typeof pool !== "object" || Array.isArray(pool)) return { problem: "is not a JSON object" };
    return { pool };
  } catch {
    return { problem: "is not JSON" };
  }
}

/** What switching a pool changes, and what keeps it from being switched. */
function planOf(pool) {
  const changes = [];
  const unexpected = [];
  let vteng = false;
  for (const [key, [from, to]] of Object.entries(moves)) {
    const value = pool[key];
    if (typeof value === "string" && value.includes("vteng.io")) vteng = true;
    if (value === from) changes.push(key);
    else if (value === to || (value === undefined && optional.has(key))) continue;
    else unexpected.push(typeof value === "string" ? `${key} is ${JSON.stringify(value)}` : `${key} is missing`);
  }
  return { changes, unexpected, vteng };
}

/** Writes a pool file whole, keeping its mode, so a reader never sees half of one. */
function writePool(file, pool) {
  const target = realpathSync(file);
  const mode = statSync(target).mode & 0o777;
  const temporary = join(dirname(target), `.${basename(target)}.switching`);
  rmSync(temporary, { force: true });
  const fd = openSync(temporary, "wx", mode);
  try {
    fchmodSync(fd, mode);
    writeSync(fd, `${JSON.stringify(pool, null, 2)}\n`);
    fsyncSync(fd);
  } finally {
    closeSync(fd);
  }
  renameSync(temporary, target);
  try {
    const directory = openSync(dirname(target), "r");
    fsyncSync(directory);
    closeSync(directory);
  } catch {
    // A directory that cannot be synced is still renamed into.
  }
}

/** Why a service is restarted for its file, or nothing where it is left as it is. */
function restartReason(service, switched, fileMs) {
  if (service.state === "running") {
    if (switched) return { why: "it runs the file this switched" };
    const started = processStartMs(service.pid);
    if (started === undefined) return { unknown: true };
    return started < Math.floor(fileMs / 1000) * 1000 ? { why: "it started before its file was switched" } : undefined;
  }
  if (["stopped", "stopping", "not loaded"].includes(service.state)) return undefined;
  return { why: `it is ${service.state}` };
}

// --------------------------------------------------------------- checks ---

function redacted(text, pool) {
  return typeof pool.clientSecret === "string" && pool.clientSecret.length > 0
    ? text.replaceAll(pool.clientSecret, "<client secret>")
    : text;
}

function tailOf(text) {
  return text
    .split("\n")
    .map((line) => line.trimEnd())
    .filter((line) => line.trim() !== "")
    .slice(-12);
}

/** A personal runner's check: its doctor polls pool.chug.gy. */
function doctorCheck(cli, file, pool) {
  const [command, ...prefix] = cli;
  const ran = run(command, [...prefix, "doctor", "--pool", file], { timeout: doctorMsMax });
  const output = redacted(`${ran.stdout}\n${ran.stderr}`, pool);
  if (output.split("\n").some((line) => line.includes(answered))) return { passed: true, said: answered };
  const why =
    ran.error?.code === "ETIMEDOUT"
      ? `its doctor ran past ${doctorMsMax / 60_000} minutes and was stopped`
      : ran.error
        ? `${command} could not run (${ran.error.code ?? ran.error.message})`
        : `its doctor did not say "${answered}"`;
  return { passed: false, said: why, tail: tailOf(output) };
}

/** A chat host's check: the image its running service heard chuggy name. */
function statusCheck(cli, file, pool) {
  const [command, ...prefix] = cli;
  const deadline = Date.now() + heardMsMax;
  let output = "";
  for (;;) {
    const ran = run(command, [...prefix, "status", "--pool", file], { timeout: 60_000 });
    output = redacted(`${ran.stdout}\n${ran.stderr}`, pool);
    if (ran.error) return { passed: false, said: `${command} could not run (${ran.error.code ?? ran.error.message})` };
    const named = /^image: chuggy names (\S+?),?(?:\s|$)/mu.exec(output)?.[1];
    if (named?.startsWith(newRegistry)) return { passed: true, said: `its service runs on chug.gy: chuggy names its image at ${moves.registryHost[1]}` };
    if (named?.startsWith(oldRegistry))
      return { passed: false, said: `its running service is still on vteng.io: chuggy names its image at ${moves.registryHost[0]}`, tail: tailOf(output) };
    // A service just restarted may not answer yet, or not have heard chuggy.
    const waiting = named !== undefined || /^service: not running$/mu.test(output);
    if (!waiting) break;
    if (Date.now() > deadline)
      return { passed: false, said: `its service named no image from chuggy in ${heardMsMax / 1000} s`, tail: tailOf(output) };
    sleep(3_000);
  }
  // A status that does not say what chuggy names: an older runner's.
  const doctored = doctorCheck(cli, file, pool);
  if (doctored.passed) return doctored;
  return { passed: false, said: "this runner's status does not say what image chuggy names, nor its doctor that pool.chug.gy answered", tail: tailOf(output) };
}

/** Where a value under `node` names vteng.io, by its path. */
function vtengPaths(node, path = "") {
  if (typeof node === "string")
    return node.includes("vteng.io") ? [`${path || "(the file)"}: ${node.match(/[A-Za-z0-9.-]*vteng\.io/u)[0]}`] : [];
  if (node === null || typeof node !== "object") return [];
  return Object.entries(node).flatMap(([key, value]) =>
    vtengPaths(value, Array.isArray(node) ? `${path}[${key}]` : path ? `${path}.${key}` : key),
  );
}

/** What else of chuggy's on this machine names vteng.io; none of it is changed here. */
function otherMentions() {
  const found = [];
  if (existsSync(runnerConfig)) {
    try {
      for (const where of vtengPaths(JSON.parse(readFileSync(runnerConfig, "utf8"))))
        found.push(`${runnerConfig} names vteng.io at ${where}`);
    } catch {
      found.push(`${runnerConfig} could not be read as JSON, so was not looked through`);
    }
  }
  let names = [];
  try {
    names = readdirSync(signInsDir);
  } catch {
    // No sign-ins, nothing to say.
  }
  for (const name of names) {
    let site;
    try {
      site = decodeURIComponent(name);
    } catch {
      continue;
    }
    if (site.includes("vteng.io") && !site.endsWith("+access"))
      found.push(
        `${join(signInsDir, name)} is a sign-in for ${site}: once signed in to https://app.chug.gy, it and its +access file can be deleted`,
      );
  }
  return found;
}

// ------------------------------------------------------------------ main ---

say(
  `chuggy's move to chug.gy on ${hostname()} (${platform}) as ${user}, ${new Date().toISOString().slice(0, 16)}Z: ${
    apply ? "switching" : "what --apply would do, changing nothing"
  }`,
);

const found = platform === "linux" ? linuxServices() : darwinServices();
const services = found.services ?? [];
const results = [];
let attention = 0;

if (found.problem !== undefined) {
  results.push(`- the runner's services could not be read, so none is restarted or checked: ${found.problem}`);
  attention++;
}

const files = new Map();
let listed = [];
try {
  listed = readdirSync(poolsDir).filter((name) => name.endsWith(".json") && !name.startsWith("."));
} catch (error) {
  if (error.code !== "ENOENT") fail(`cannot read ${poolsDir}: ${error.code ?? error.message}`);
}
for (const name of listed.sort()) files.set(canonical(join(poolsDir, name)), join(poolsDir, name));
for (const service of services) {
  if (service.pool === undefined) {
    results.push(`- ${shortName(service.name)}: names no pool file I can read, so is left as it is`);
    attention++;
  } else if (!files.has(canonical(service.pool))) files.set(canonical(service.pool), service.pool);
}
say(`pool files: ${files.size} (${poolsDir}${files.size > listed.length ? ", and others its services name" : ""})`);
say("");
for (const line of results) say(line);

for (const [real, file] of files) {
  const label = shortName(basename(file));
  const read = readPool(file);
  if (read.pool === undefined) {
    results.push(`- ${label}: left as it is, since it ${read.problem}`);
    say(results.at(-1));
    attention++;
    continue;
  }
  const { pool } = read;
  const what = `${pool.kind ?? "pool"} ${pool.tenant ?? "?"} ${label}`;
  const { changes, unexpected, vteng } = planOf(pool);
  if (unexpected.length > 0) {
    if (vteng) {
      results.push(`- ${what}: left as it is, since ${unexpected.join(" and ")}`);
      attention++;
    } else results.push(`- ${what}: names neither vteng.io nor chug.gy (another site's pool), left alone`);
    say(results.at(-1));
    continue;
  }
  const serving = services.filter((service) => service.pool !== undefined && canonical(service.pool) === real);
  const chat = pool.kind === "ChatHost";

  if (!apply) {
    const parts = [changes.length === 0 ? "already on chug.gy" : `would switch ${changes.join(", ")} to chug.gy`];
    if (serving.length === 0) parts.push("no service of the runner's runs it");
    for (const service of serving) {
      const reason = restartReason(service, changes.length > 0, statSync(real).mtimeMs);
      parts.push(
        reason?.why !== undefined
          ? `would restart ${shortName(service.name)} (${service.state}), since ${reason.why}${chat ? ", which ends the chat sessions it is running" : ""}`
          : reason?.unknown
            ? `${shortName(service.name)} is running, and when it started cannot be told`
            : `${shortName(service.name)} is ${service.state}, left so`,
      );
    }
    results.push(`- ${what}: ${parts.join("; ")}`);
    say(results.at(-1));
    continue;
  }

  const parts = [];
  if (changes.length === 0) parts.push("already on chug.gy");
  else {
    for (const key of changes) pool[key] = moves[key][1];
    try {
      writePool(file, pool);
    } catch (error) {
      results.push(`- ${what}: NOT switched, since the file could not be written (${error.code ?? error.name})`);
      say(results.at(-1));
      attention++;
      continue;
    }
    parts.push(`switched ${changes.join(", ")}`);
  }
  const fileMs = statSync(real).mtimeMs;
  let needs = false;
  let running = false;
  if (serving.length === 0) {
    parts.push("no service of the runner's runs it: if it runs some other way, restart it, then run this again");
    needs = true;
  }
  for (const service of serving) {
    const reason = restartReason(service, changes.length > 0, fileMs);
    if (reason?.why !== undefined) {
      say(`  restarting ${shortName(service.name)}, since ${reason.why} …`);
      const restarted = platform === "linux" ? linuxRestart(service) : darwinRestart(service);
      parts.push(`${shortName(service.name)} ${restarted.said}`);
      if (!restarted.ok) needs = true;
      else running = true;
    } else if (reason?.unknown) {
      parts.push(`${shortName(service.name)} is running, and when it started cannot be told: restart it, then run this again`);
      needs = true;
      running = true;
    } else {
      parts.push(`${shortName(service.name)} ${service.state}, not restarted`);
      if (service.state === "running") running = true;
    }
  }
  const cli = serving[0]?.cli ?? [runnerBinary];
  let checked;
  if (chat && !running) checked = { passed: true, said: "not running, so not checked" };
  else {
    say(`  checking it with its runner's ${chat ? "status" : "doctor"} …`);
    checked = chat ? statusCheck(cli, file, pool) : doctorCheck(cli, file, pool);
  }
  if (!checked.passed) needs = true;
  parts.push(`check: ${checked.passed ? checked.said : `FAILED, ${checked.said}`}`);
  if (needs) attention++;
  const lines = [`- ${what}: ${parts.join("; ")}`, ...(checked.tail ?? []).map((line) => `    | ${line}`)];
  results.push(...lines);
  for (const line of lines) say(line);
}

if (files.size === 0) {
  results.push(
    `- no pool file and no service of the runner's for ${user} here: if a runner or chat host runs on this machine, it runs as another user, and this is run as that user`,
  );
  attention++;
}

const others = otherMentions();
say("");
say("---- send Geoff everything from here down ----");
say(`chuggy's move to chug.gy on ${hostname()} (${platform}) as ${user}: ${apply ? "--apply" : "dry run"}`);
for (const line of results) say(line);
if (others.length > 0) {
  say("Also naming vteng.io here, which this does not change:");
  for (const other of others) say(`- ${other}`);
}
if (!apply)
  say(attention > 0 ? `Nothing was changed. ${attention} of these needs Geoff whatever --apply does.` : "Nothing was changed. Run again with --apply to do it.");
else
  say(attention > 0 ? `${attention} of these needs Geoff.` : "Done: every pool here is on chug.gy, and its service runs it.");
process.exit(apply && attention > 0 ? 1 : 0);
