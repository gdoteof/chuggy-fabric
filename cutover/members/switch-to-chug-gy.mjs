#!/usr/bin/env node
/**
 * Moves this machine's chuggy runners and chat hosts from the vteng.io names
 * to chug.gy, in place. Each pool file keeps its credential, owner and name;
 * four of its keys change, from gtr's endpoints to AKS's. A machine still on
 * gtr's after 2026-12-18 stops taking work (cutover/README.md, "After").
 *
 *     node switch-to-chug-gy.mjs            says what it would do, changes nothing
 *     node switch-to-chug-gy.mjs --apply    switches, restarts, checks
 *
 * Run it as the user the runner runs as, with Node 18 or later. It reads the
 * pool files in ~/.config/chuggy/pools (on Linux, $XDG_CONFIG_HOME/chuggy/pools
 * where that is set) and changes a file only where each of the four keys holds
 * gtr's value or chug.gy's: any other value leaves the file as it is, and is
 * named. A switched file's service is restarted where it was running or had
 * failed, and left stopped where it was stopped; a chat host's restart ends
 * the sessions it is running. Each file on chug.gy is then checked with the
 * runner's own `doctor`, run as its service runs it, which polls pool.chug.gy
 * with a token from auth.chug.gy.
 *
 * Nothing it prints holds a credential: a pool file is never printed, a
 * sign-in file is never read, and a doctor's output is printed with the pool's
 * client secret taken out.
 */

import { spawnSync } from "node:child_process";
import {
  chmodSync,
  existsSync,
  readFileSync,
  readdirSync,
  renameSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { homedir, hostname } from "node:os";
import { basename, dirname, isAbsolute, join } from "node:path";

/** Each key that names an endpoint, gtr's value and chug.gy's. */
const moves = {
  tokenUrl: ["https://auth.vteng.io/oauth2/token", "https://auth.chug.gy/oauth2/token"],
  audience: ["https://chuggy.vteng.io/api", "https://app.chug.gy/api"],
  planeUrl: ["https://chuggy-pool.vteng.io/", "https://pool.chug.gy/"],
  registryHost: ["chuggy-registry.vteng.io", "registry.chug.gy"],
};

/** What a doctor prints when chug.gy's pool plane answered its poll. */
const answered = `${moves.planeUrl[1]} answered a poll`;

/** How long one doctor may take, and a restarted service to come up. */
const doctorMsMax = 180_000;
const startMsMax = 15_000;
/** How long a restarted service has to stay up, so one that exits at once is seen. */
const settleMs = 3_000;

const usage = "usage: node switch-to-chug-gy.mjs [--apply]";

function fail(message) {
  console.error(`switch-to-chug-gy: ${message}`);
  process.exit(2);
}

const args = process.argv.slice(2);
if (args.some((arg) => arg !== "--apply")) fail(usage);
const apply = args.includes("--apply");

// The suite runs the Mac's path on Linux by naming the platform here.
const platform = process.env.CHUGGY_SWITCH_PLATFORM ?? process.platform;
if (platform !== "linux" && platform !== "darwin")
  fail(`chuggy runs on Linux and macOS, and this is ${platform}`);
if (process.getuid() === 0)
  fail("run this as the user the runner runs as, not as root: the pool files are that user's");

const home = homedir();
const uid = process.getuid();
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

/**
 * A pool file's object, or why it is not one. JSON.parse's own message quotes
 * the text, which holds the pool's credential, so it is not passed on.
 */
function readPool(file) {
  let text;
  try {
    text = readFileSync(file, "utf8");
  } catch (error) {
    return { problem: `cannot be read (${error.code ?? error.name})` };
  }
  try {
    const pool = JSON.parse(text);
    if (pool === null || typeof pool !== "object" || Array.isArray(pool))
      return { problem: "is not a JSON object" };
    return { pool };
  } catch {
    return { problem: "is not JSON" };
  }
}

/** What switching a pool changes, and what keeps it from being switched. */
function planOf(pool) {
  const changes = [];
  const unexpected = [];
  for (const [key, [from, to]] of Object.entries(moves)) {
    const value = pool[key];
    if (value === from) changes.push(key);
    else if (value !== to)
      unexpected.push(
        typeof value === "string" ? `${key} is ${JSON.stringify(value)}` : `${key} is missing`,
      );
  }
  return { changes, unexpected };
}

/** Writes a pool file whole, keeping its mode, so a reader never sees half of one. */
function writePool(file, pool) {
  const mode = statSync(file).mode & 0o777;
  const temporary = join(dirname(file), `.${basename(file)}.switching`);
  rmSync(temporary, { force: true });
  writeFileSync(temporary, `${JSON.stringify(pool, null, 2)}\n`, { mode, flag: "wx" });
  chmodSync(temporary, mode);
  renameSync(temporary, file);
}

// ------------------------------------------------------------------ Linux ---

/** The unit chuggy-linux names for a pool file, escaped as it escapes one. */
function unitNameOf(file) {
  let escaped = "";
  for (const byte of Buffer.from(basename(file, ".json"), "utf8")) {
    const char = String.fromCharCode(byte);
    escaped += /^[A-Za-z0-9:_.-]$/u.test(char) ? char : `\\x${byte.toString(16).padStart(2, "0")}`;
  }
  return `chuggy-linux-${escaped}.service`;
}

function unitProperties(unit) {
  const shown = run("systemctl", [
    "--user",
    "show",
    unit,
    "--property=LoadState,ActiveState,SubState,FragmentPath",
  ]);
  if (shown.status !== 0) return undefined;
  const properties = {};
  for (const line of shown.stdout.split("\n")) {
    const at = line.indexOf("=");
    if (at > 0) properties[line.slice(0, at)] = line.slice(at + 1);
  }
  return properties;
}

/** A unit file's ExecStart, quoted as chuggy-linux quotes it or split on spaces. */
function execStartArgv(unitText) {
  const line = unitText.split("\n").find((each) => each.startsWith("ExecStart="));
  if (line === undefined) return [];
  const rest = line.slice("ExecStart=".length);
  const quoted = [...rest.matchAll(/"((?:[^"\\]|\\.)*)"/gu)];
  if (quoted.length > 0)
    return quoted.map(([, each]) =>
      each.replace(/\\(.)|%%|\$\$/gu, (escape, char) => char ?? escape[0]),
    );
  return rest.trim().split(/\s+/u);
}

function linuxService(file) {
  // The unit named for the file, or the one unit 0.1 wrote, where it serves this file.
  for (const unit of [unitNameOf(file), "chuggy-linux.service"]) {
    const properties = unitProperties(unit);
    if (properties === undefined || properties.LoadState !== "loaded") continue;
    let argv = [];
    try {
      argv = execStartArgv(readFileSync(properties.FragmentPath, "utf8"));
    } catch {
      // A unit whose file cannot be read is restarted, and its doctor is the one on PATH.
    }
    const pool = argv.indexOf("--pool");
    if (unit === "chuggy-linux.service" && (pool < 0 || argv[pool + 1] !== file)) continue;
    return {
      name: unit,
      state: properties.ActiveState,
      doctor: pool >= 2 ? [argv[0], argv[1]] : ["chuggy-linux"],
    };
  }
  return undefined;
}

function linuxRestart(service) {
  if (!["active", "activating", "reloading", "deactivating", "failed"].includes(service.state))
    return `left ${service.state}: it uses chug.gy when next started`;
  const restarted = run("systemctl", ["--user", "restart", service.name]);
  if (restarted.status !== 0)
    return `did not restart: ${(restarted.stderr || restarted.stdout).trim()}`;
  const deadline = Date.now() + startMsMax;
  let state = unitProperties(service.name)?.ActiveState;
  while (state !== "active" && Date.now() < deadline) {
    sleep(500);
    state = unitProperties(service.name)?.ActiveState;
  }
  if (state === "active") {
    sleep(settleMs);
    state = unitProperties(service.name)?.ActiveState;
  }
  return state === "active"
    ? "restarted, running"
    : `restarted, then ${state ?? "unknown"}: see journalctl --user -u ${service.name}`;
}

// ------------------------------------------------------------------ macOS ---

function xmlUnescaped(text) {
  return text
    .replaceAll("&lt;", "<")
    .replaceAll("&gt;", ">")
    .replaceAll("&quot;", '"')
    .replaceAll("&apos;", "'")
    .replaceAll("&amp;", "&");
}

function launchctlState(target) {
  const printed = run("launchctl", ["print", target]);
  if (printed.status !== 0) return undefined;
  return /^\s*state = running$/mu.test(printed.stdout) ? "running" : "not running";
}

function darwinService(file) {
  const label = `chuggy-darwin.${basename(file, ".json")}`;
  const plist = join(home, "Library", "LaunchAgents", `${label}.plist`);
  let text;
  try {
    text = readFileSync(plist, "utf8");
  } catch {
    return undefined;
  }
  const array = /<key>ProgramArguments<\/key>\s*<array>([\s\S]*?)<\/array>/u.exec(text)?.[1] ?? "";
  const argv = [...array.matchAll(/<string>([^<]*)<\/string>/gu)].map(([, each]) => xmlUnescaped(each));
  const pool = argv.indexOf("--pool");
  if (pool >= 0 && argv[pool + 1] !== file) return undefined;
  // chuggy-darwin loads an agent written for the background session in the
  // user's `user` domain, and any other in their desktop session's `gui`.
  const background = /<key>LimitLoadToSessionType<\/key>\s*<string>Background<\/string>/u.test(text);
  const domains = background ? [`user/${uid}`] : [`gui/${uid}`, `user/${uid}`];
  for (const domain of domains) {
    const state = launchctlState(`${domain}/${label}`);
    if (state !== undefined)
      return {
        name: `${domain}/${label}`,
        state,
        doctor: pool >= 2 ? [argv[0], argv[1]] : ["chuggy-darwin"],
      };
  }
  return {
    name: label,
    state: "not loaded",
    doctor: pool >= 2 ? [argv[0], argv[1]] : ["chuggy-darwin"],
  };
}

function darwinRestart(service) {
  if (service.state === "not loaded")
    return "not loaded: it uses chug.gy when next loaded";
  const kicked = run("launchctl", ["kickstart", "-k", service.name]);
  if (kicked.status !== 0) return `did not restart: ${(kicked.stderr || kicked.stdout).trim()}`;
  const deadline = Date.now() + startMsMax;
  let state = launchctlState(service.name);
  while (state !== "running" && Date.now() < deadline) {
    sleep(500);
    state = launchctlState(service.name);
  }
  if (state === "running") {
    sleep(settleMs);
    state = launchctlState(service.name);
  }
  return state === "running"
    ? "restarted, running"
    : `restarted, then ${state ?? "gone"}: see ~/Library/Logs/chuggy-darwin`;
}

// ---------------------------------------------------------------- checks ---

/** The runner's doctor for one pool, run by the node and CLI its service runs. */
function doctor(service, file, pool) {
  const [command, ...prefix] = service?.doctor ?? [platform === "linux" ? "chuggy-linux" : "chuggy-darwin"];
  const ran = run(command, [...prefix, "doctor", "--pool", file], { timeout: doctorMsMax });
  let output = `${ran.stdout}\n${ran.stderr}`;
  if (typeof pool.clientSecret === "string" && pool.clientSecret.length > 0)
    output = output.replaceAll(pool.clientSecret, "<client secret>");
  if (output.split("\n").some((line) => line.includes(answered)))
    return { passed: true, said: answered };
  const tail = output
    .split("\n")
    .map((line) => line.trimEnd())
    .filter((line) => line.trim() !== "")
    .slice(-12);
  const why = ran.error
    ? `${command} could not run: ${ran.error.code ?? ran.error.message}`
    : `no "${answered}" in its doctor's output`;
  return { passed: false, said: why, tail };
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
  let signIns = [];
  try {
    signIns = readdirSync(signInsDir);
  } catch {
    // No sign-ins, nothing to say.
  }
  for (const name of signIns) {
    let site;
    try {
      site = decodeURIComponent(name);
    } catch {
      continue;
    }
    if (site.includes("vteng.io") && !site.endsWith("+access"))
      found.push(
        `a sign-in for ${site}: sign in to https://app.chug.gy instead, then this file and its +access can be deleted`,
      );
  }
  return found;
}

// ------------------------------------------------------------------- main ---

/** A pool file's or service's name, cut to its start and end where long. */
function shortName(name) {
  return name.length <= 48 ? name : `${name.slice(0, 26)}…${name.slice(-21)}`;
}

let files = [];
try {
  files = readdirSync(poolsDir)
    .filter((name) => name.endsWith(".json") && !name.startsWith("."))
    .sort();
} catch (error) {
  if (error.code !== "ENOENT") fail(`cannot read ${poolsDir}: ${error.code ?? error.message}`);
}

console.log(
  `chuggy's move to chug.gy on ${hostname()} (${platform}), ${new Date().toISOString().slice(0, 16)}Z: ${apply ? "switching" : "what --apply would do, changing nothing"}`,
);
console.log(`pool files: ${poolsDir}, ${files.length} of them`);
console.log("");

const lines = [];
let attention = 0;
for (const name of files) {
  const file = join(poolsDir, name);
  const read = readPool(file);
  if (read.pool === undefined) {
    lines.push(`- ${shortName(name)}: left as it is, since it ${read.problem}`);
    attention++;
    continue;
  }
  const { pool } = read;
  const what = `${pool.kind ?? "pool"} ${pool.tenant ?? "?"} ${shortName(name)}`;
  const { changes, unexpected } = planOf(pool);
  if (unexpected.length > 0) {
    lines.push(`- ${what}: left as it is, since ${unexpected.join(" and ")}`);
    attention++;
    continue;
  }
  const service = platform === "linux" ? linuxService(file) : darwinService(file);
  const serviceSaid = service === undefined ? "no service of the runner's serves it" : `service ${shortName(service.name)} (${service.state})`;
  if (!apply) {
    const chat = pool.kind === "ChatHost" ? ", which ends the chat sessions it is running" : "";
    lines.push(
      changes.length === 0
        ? `- ${what}: already on chug.gy; ${serviceSaid}`
        : `- ${what}: would switch ${changes.join(", ")} to chug.gy; ${serviceSaid}${
            service !== undefined && !["inactive", "not loaded"].includes(service.state) ? `, which --apply restarts${chat}` : ""
          }`,
    );
    continue;
  }
  let said;
  if (changes.length === 0) said = "already on chug.gy";
  else {
    for (const key of changes) pool[key] = moves[key][1];
    try {
      writePool(file, pool);
    } catch (error) {
      lines.push(`- ${what}: NOT switched, the file could not be written (${error.code ?? error.name})`);
      attention++;
      continue;
    }
    said = `switched ${changes.join(", ")}`;
  }
  let restarted = service === undefined ? "no service of the runner's serves it: start it as you do" : "";
  if (service !== undefined)
    restarted = `service ${shortName(service.name)} ${
      changes.length === 0 ? `${service.state}, not restarted` : platform === "linux" ? linuxRestart(service) : darwinRestart(service)
    }`;
  const checked = doctor(service, file, pool);
  if (!checked.passed || /did not restart|restarted, then/u.test(restarted)) attention++;
  lines.push(`- ${what}: ${said}; ${restarted}; check: ${checked.passed ? checked.said : `FAILED, ${checked.said}`}`);
  for (const line of checked.tail ?? []) lines.push(`    | ${line}`);
}
if (files.length === 0) lines.push("- no pool files: no runner or chat host is registered for this user here");
for (const line of lines) console.log(line);

const others = otherMentions();
if (others.length > 0) {
  console.log("");
  console.log("Also naming vteng.io here, which this does not change:");
  for (const other of others) console.log(`- ${other}`);
}

console.log("");
if (!apply) {
  console.log(
    attention > 0
      ? `Nothing was changed. ${attention} of these is left as it is either way: send this output to Geoff.`
      : "Nothing was changed. Run again with --apply to do it.",
  );
} else {
  console.log(
    attention > 0
      ? `${attention} of these needs Geoff: send him this whole output.`
      : "Done: every pool here is on chug.gy and answered. Send this output to Geoff.",
  );
}
process.exit(apply && attention > 0 ? 1 : 0);
