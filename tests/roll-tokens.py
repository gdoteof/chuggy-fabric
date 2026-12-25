#!/usr/bin/env python3
"""Run infra/cloudflare/roll-tokens.py against a fake Cloudflare, Key Vault,
state and cluster.

    roll-tokens.py <repository root> <work directory>

The script is loaded by this Python from a copy of infra/cloudflare, with
stand-ins for `az`, `kubectl` and `terraform` alone on PATH and its connection
to Cloudflare made to a server on loopback. The fake Cloudflare honours an
administrator in its own account alone, and a roll changes the token's value.
The fake cluster copies the vault into a Secret when its ExternalSecret is
annotated, by the keys cluster/aks/secrets/ maps.

ITS TABLES ARE THE TREE'S. Every `cloudflare_account_token` under
infra/cloudflare but those in IMPORTED, whose values no state holds, is one it
rolls, by the name and through the administrator of the provider declared
there, and none else; the vault secrets it writes are `local.token_secrets`;
each ExternalSecret's keys are the ones cluster/aks/secrets/ gives it.

THE CASES, each from a fresh state, are the functions named `case_`: what each
one shows is its docstring. In every one no administrator's value and no
token's, old or new, is in what it prints, in a command's arguments or
environment, or in a file beside it or in its temporary directory.

WHAT IT CANNOT SHOW: that Cloudflare's API, `az`, `kubectl` and External
Secrets answer as these do.

Exit 0 clean, 1 on a failure.
"""

import base64
import contextlib
import hashlib
import http.client
import http.server
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import threading
from pathlib import Path

ROOT, WORK = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
LAYER, SECRETS = ROOT / "infra/cloudflare", ROOT / "cluster/aks/secrets"
ENDPOINT = "azurerm_key_vault_secret.postgres_backup_r2_endpoint"
IMPORTED = {"claude_sessions", "company_claude_sessions", "kratos_courier", "company_dns"}
EXPIRES = "2027-01-31T04:59:00Z"
sys.dont_write_bytecode = True
failures = []

FAKE = r'''#!PYTHON -I
import base64, json, os, sys
from pathlib import Path
home = Path(__file__).resolve().parent.parent
state = json.loads((home / "state.json").read_text())
program, argv = Path(sys.argv[0]).name, sys.argv[1:]
given = sys.stdin.read()
state["log"].append([program, *argv])
state["environments"].append(dict(os.environ))
def end(status=0, out="", error=""):
    (home / "state.json").write_text(json.dumps(state))
    sys.stdout.write(out)
    sys.stderr.write(error)
    sys.exit(status)
def option(name):
    return argv[argv.index(name) + 1] if name in argv else None
for words in state["refuses"]:
    if words in " ".join([program, *argv]):
        end(1, error="refused: " + given)
if program == "terraform" and argv[1:] == ["state", "list"]:
    end(out="\n".join(state["managed"]) + "\n")
if program == "az" and argv[:3] == ["keyvault", "secret", "show"]:
    end(out=state["vault"][option("--name")]["value"] + "\n")
if program == "az" and argv[:3] == ["keyvault", "secret", "set"] and option("--file") == "/dev/stdin":
    state["vault"][option("--name")] = {
        "value": given, "expires": option("--expires"), "type": option("--description")}
    end()
if program == "kubectl" and argv[:3:2] == ["--context", "--namespace"] and argv[1] == "chuggy-production":
    name, verb = argv[3], argv[4:]
    if verb[:3] == ["annotate", "--overwrite", "externalsecret"] and verb[4].startswith("force-sync="):
        if not state["stuck"]:
            state["cluster"][f"{name}/{verb[3]}"] = {
                key: base64.b64encode(state["vault"][source]["value"].encode()).decode()
                for key, source in state["mapped"][verb[3]].items()}
        end()
    if verb[:2] == ["get", "secret"]:
        end(out=json.dumps({"data": state["cluster"].get(f"{name}/{verb[2]}", {})}))
    if verb[0] in ("get", "rollout"):
        end()
end(64, error="no such command")
'''


class Cloudflare(http.server.BaseHTTPRequestHandler):
    accounts = {}
    rolled = []
    lose = None

    def log_message(self, *_):
        pass

    def answer(self, status, result, **more):
        body = json.dumps({"success": status == 200, "errors": [] if status == 200 else [{"code": status}],
                           "result": result, **more}).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.serve("GET")

    def do_PUT(self):
        self.serve("PUT")

    def serve(self, method):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        bearer = (self.headers.get("Authorization") or "").removeprefix("Bearer ")
        mine = {id_: a for id_, a in self.accounts.items() if a["administrator"] == bearer}
        path, _, query = self.path.partition("?")
        if not mine:
            return self.answer(403, None)
        if (method, path) == ("GET", "/client/v4/accounts"):
            others = [{"id": "f" * 32, "name": "Another"}] if any(a["name"] == "Chuggy" for a in mine.values()) else []
            return self.answer(200, others + [{"id": id_, "name": a["name"]} for id_, a in mine.items()])
        account = mine.get(path.split("/")[4])
        if account and method == "GET" and path.endswith("/tokens"):
            page = int(re.search(r"(?:^|&)page=(\d+)", query)[1])
            shown = [{k: v for k, v in t.items() if k != "value"} for t in account["tokens"]]
            return self.answer(200, shown[(page - 1) * 2:page * 2], result_info={"total_pages": (len(shown) + 1) // 2})
        for token in account["tokens"] if account else []:
            if method == "PUT" and path.endswith(f"/tokens/{token['id']}/value"):
                if token["name"] == self.lose:
                    return self.answer(500, None)
                token["value"] = "new-" + hashlib.sha256(token["value"].encode()).hexdigest()[:36]
                self.rolled.append(token["name"])
                return self.answer(200, token["value"])
        return self.answer(404, None)


def same(what, found, wanted):
    if found != wanted:
        failures.append(f"{what}: {found!r}, not {wanted!r}")


def holds(what, text, *phrases):
    for phrase in phrases:
        if phrase not in text:
            failures.append(f"{what}: does not say {phrase!r}: {text!r}")


def load(directory):
    spec = importlib.util.spec_from_file_location("roll_tokens", directory / "roll-tokens.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# What cluster/aks/secrets/ maps: each ExternalSecret's keys, to the vault's.
MAPPED = {}
for path in SECRETS.glob("*.yaml"):
    for document in re.split(r"^---$", path.read_text(), flags=re.M):
        name = re.search(r"^  externalSecretName: (\S+)$", document, re.M)
        if name:
            MAPPED[name[1]] = dict(re.findall(r"- secretKey: (\S+)\n\s+remoteRef: \{ key: (\S+) \}", document))


def tables(script):
    """The script's tables against the tree's declarations."""
    text = "\n".join(path.read_text() for path in sorted(LAYER.glob("*.tf")))
    through = {None: script.CHUGGY, "personal": script.PERSONAL, "company": script.COMPANY}
    declared = {}
    for block, body in re.findall(r'^resource "cloudflare_account_token" "(\w+)" \{\n(.*?)^\}', text, re.M | re.S):
        provider = re.search(r"^  provider\s*=\s*cloudflare\.(\w+)", body, re.M)
        if block not in IMPORTED:
            declared[block] = (through[provider and provider[1]], re.search(r'^  name\s*=\s*"([^"]+)"', body, re.M)[1])
    same("the tokens it rolls", script.TOKENS, declared)
    same("the tokens rolled, each once", sorted(t for e in script.ROLLS for t in e["tokens"]), sorted(declared))
    listed = re.search(r"token_secrets = toset\(\[(.*?)\]\)", text, re.S)[1]
    same("the secrets it writes", sorted(s for e in script.ROLLS for s in e["secrets"]),
         sorted(re.findall(r'"([^"]+)"', listed)))
    for entry in script.ROLLS:
        reads = {name for name, keys in MAPPED.items() if set(keys.values()) & set(entry["secrets"])}
        same(f"what reads {entry['tokens']}", {entry["synced"][1]} if "synced" in entry else set(), reads)
        if "synced" in entry:
            _, name, keys = entry["synced"]
            same(f"{name}'s keys", {s: k for k, s in MAPPED[name].items() if s in entry["secrets"]}, keys)


class World:
    """One fresh state, and the script in it."""

    def __init__(self, name):
        self.name, self.home = name, WORK / name
        self.layer = self.home / "layer"
        self.layer.mkdir(parents=True)
        for file in ("roll-tokens.py", "readers.json"):
            shutil.copy(LAYER / file, self.layer)
        (self.home / "bin").mkdir()
        (self.home / "tmp").mkdir()
        for program in ("az", "kubectl", "terraform"):
            fake = self.home / "bin" / program
            fake.write_text(FAKE.replace("PYTHON", sys.executable, 1))
            fake.chmod(0o755)
        self.script = load(self.layer)
        self.script.SYNC_SECONDS = 0
        self.script.connection = lambda: http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
        self.accounts, self.vault = {}, {}
        for number, admin in enumerate(self.script.ACCOUNTS):
            value = f"old-administrator-{number}"
            self.vault[admin] = {"value": value, "expires": None, "type": None}
            self.accounts[str(number) * 32] = {
                "administrator": value, "name": ["Chuggy", "Second", "Company"][number],
                "tokens": [{"id": f"id-{block}", "name": called, "status": "active", "value": f"old-value-{block}",
                            **({"expires_on": EXPIRES} if block == "cutover" else {})}
                           for block, (its, called) in self.script.TOKENS.items() if its == admin]}
        for entry in self.script.ROLLS:
            for secret in entry["secrets"]:
                self.vault[secret] = {"value": f"old-{secret}", "expires": None, "type": None}
        self.vault["postgres-backup-r2-endpoint"] = {"value": "https://r2", "expires": None, "type": None}
        for secret in {s for name in ("chuggy-hosting-api", "postgres-backup-r2") for s in MAPPED[name].values()}:
            self.vault.setdefault(secret, {"value": "another", "expires": None, "type": None})
        self.managed = [f"cloudflare_account_token.{block}" for block in self.script.TOKENS] + [
            ENDPOINT, "data.azurerm_key_vault.main", 'azapi_resource.token_secret["cloudflare-token-readers"]']
        self.refuses, self.stuck, self.lose = [], False, None

    def token(self, block):
        return next(t for a in self.accounts.values() for t in a["tokens"] if t["id"] == f"id-{block}")

    def run(self, *asked):
        state = self.home / "state.json"
        state.write_text(json.dumps({
            "vault": self.vault, "cluster": {}, "mapped": MAPPED, "managed": self.managed, "log": [],
            "environments": [], "refuses": self.refuses, "stuck": self.stuck}))
        secret = [a["administrator"] for a in self.accounts.values()]
        secret += [t["value"] for a in self.accounts.values() for t in a["tokens"]]
        Cloudflare.accounts, Cloudflare.rolled, Cloudflare.lose = self.accounts, [], self.lose
        out, error = io.StringIO(), io.StringIO()
        os.environ.update(PATH=str(self.home / "bin"), TMPDIR=str(self.home / "tmp"))
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(error):
            self.status = self.script.main(list(asked))
        self.out, self.error, self.rolled = out.getvalue(), error.getvalue(), list(Cloudflare.rolled)
        after = json.loads(state.read_text())
        self.log = [" ".join(command) for command in after["log"]]
        self.after, self.cluster = after["vault"], after["cluster"]
        self.written = sorted(name for name in self.after if self.after[name] != self.vault.get(name))
        # No value anywhere but Cloudflare, the vault and the Secret.
        new = [t["value"] for a in self.accounts.values() for t in a["tokens"]]
        secret += new + [hashlib.sha256(value.encode()).hexdigest() for value in new]
        files = [p for top in ("layer", "tmp") for p in (self.home / top).rglob("*") if p.is_file()]
        same(f"{self.name}: the files left", sorted(p.name for p in files), ["readers.json", "roll-tokens.py"])
        seen = {"output": self.out + self.error, "an argument": "\n".join(self.log),
                "an environment": json.dumps(after["environments"]),
                "a file": "".join(p.read_text() for p in files)}
        for where, text in seen.items():
            if any(value in text for value in secret):
                failures.append(f"{self.name}: a value is in {where}")
        return self


def case_all(world):
    """None named: every token is rolled, each secret holds the new value in
    the shape its reader takes, `cutover`'s with the token's expiry, and each
    reader in the cluster has it, the Hosting API restarted after that."""
    world.run()
    same("all: exit", (world.status, world.error), (0, ""))
    same("all: rolled", len(world.rolled), len(world.script.TOKENS))
    value = {block: world.token(block)["value"] for block in world.script.TOKENS}
    held = {name: secret["value"] for name, secret in world.after.items()}
    same("all: hosting", held["chuggy-hosting-api-cloudflare-api-token"], value["hosting_api"])
    same("all: cutover", held["cloudflare-token-cutover"], value["cutover"])
    same("all: R2 ID", held["postgres-backup-r2-access-key-id"], "id-postgres_backups")
    same("all: R2 key", held["postgres-backup-r2-secret-access-key"],
         hashlib.sha256(value["postgres_backups"].encode()).hexdigest())
    same("all: readers", json.loads(held["cloudflare-token-readers"]), {
        "CLOUDFLARE_API_TOKEN": value["reader"], "TF_VAR_personal_token_admin": value["reader_personal"],
        "TF_VAR_company_token_admin": value["reader_company"], "TF_VAR_company_dns_token": value["reader_company_dns"]})
    same("all: expiries", {name: world.after[name]["expires"] for name in world.written},
         {name: EXPIRES if name == "cloudflare-token-cutover" else None for name in world.written})
    same("all: the Secret", base64.b64decode(world.cluster["chuggy-hosting/chuggy-hosting-api"][
        "cloudflare-api-token"]).decode(), value["hosting_api"])
    wanted = ["az keyvault secret set", "annotate --overwrite externalsecret chuggy-hosting-api",
              "rollout restart deployment/api", "rollout status deployment/api"]
    at = [next((i for i, line in enumerate(world.log) if words in line), -1) for words in wanted]
    same("all: write, sync, restart, wait", (at == sorted(at), min(at) >= 0), (True, True))


def case_one(world):
    """One named: it alone is rolled, through its administrator alone."""
    world.run("cutover")
    same("one", (world.status, world.rolled, world.written), (0, ["chuggy-cutover"], ["cloudflare-token-cutover"]))
    same("one: administrators read", [line for line in world.log if "secret show" in line and
                                      "--name cloudflare-token-admin-personal " not in line], [])


def case_one_reader(world):
    """One reader named rolls the four, which share a secret."""
    world.run("reader_company")
    same("one reader", (world.status, len(world.rolled), world.written), (0, 4, ["cloudflare-token-readers"]))


def case_unknown(world):
    """A token it does not know: exit 2, and nothing is asked of anything."""
    world.run("claude_sessions")
    same("unknown", (world.status, world.log, world.rolled), (2, [], []))


def refused(world, *phrases, asked=()):
    world.run(*asked)
    same(f"{world.name}: refused before any roll", (world.status, world.rolled, world.written), (1, [], []))
    holds(world.name, world.error, *phrases)


def case_stale_state(world):
    """A state that still manages a token's secret."""
    world.managed.append("azurerm_key_vault_secret.readers")
    refused(world, "azurerm_key_vault_secret.readers", "apply this directory first")


def case_unmade(world):
    """A token the state does not manage."""
    world.managed.remove("cloudflare_account_token.cutover")
    refused(world, "cloudflare_account_token.cutover")


def case_no_state(world):
    """A state that cannot be read."""
    world.refuses = ["state list"]
    refused(world, "terraform")


def case_missing(world):
    """A token its account does not hold."""
    world.token("cutover")["name"] = "another"
    refused(world, "cutover's account holds 0 tokens")


def case_twice(world):
    """Two tokens of one name, the second past the first page."""
    next(a for a in world.accounts.values() if a["name"] == "Company")["tokens"].append(
        {**world.token("reader_company"), "id": "id-twin"})
    refused(world, "2 tokens named chuggy-reader")


def case_expired(world):
    """A token that is not active."""
    world.token("cutover")["status"] = "expired"
    refused(world, "cutover is expired")


def case_no_consumer(world):
    """A cluster without the ExternalSecret a roll would refresh."""
    world.refuses = ["get externalsecret postgres-backup-r2"]
    refused(world, "kubectl")


def case_roll_refused(world):
    """The last reader's roll fails: the readers' secret is as it was, the
    three rolled are named as dead in it, and the fourth as not rolled."""
    world.lose = "chuggy-reader-dns"
    world.run("reader")
    same("roll refused", (world.status, len(world.rolled), world.written), (1, 3, []))
    holds("roll refused", world.out, "rolled: reader, reader_personal, reader_company\n")
    holds("roll refused", world.error, "NOT in the vault", "dead: reader, reader_personal, reader_company:",
          "not rolled, or the answer was lost: reader_company_dns", "HTTP 500")


def case_write_refused(world):
    """The vault refuses the first secret, saying the value back: it is named,
    nothing after it is rolled, and what `az` said is printed without it."""
    world.refuses = ["secret set"]
    world.run()
    same("write refused", (world.status, world.rolled, world.written), (1, ["chuggy-hosting-api"], []))
    holds("write refused", world.error, "refused: ***", "NOT in the vault", "not rolled, or the answer was lost: post")


def case_never_synced(world):
    """The Secret never holds the new value: the API is not restarted, and the
    token is not called missing from the vault, which has it."""
    world.stuck = True
    world.run("hosting_api")
    same("never synced", (world.status, world.written, [line for line in world.log if "rollout" in line]),
         (1, ["chuggy-hosting-api-cloudflare-api-token"], []))
    holds("never synced", world.error, "chuggy-hosting/chuggy-hosting-api does not hold the new value")
    same("never synced: called dead", "NOT in the vault" in world.error, False)


def case_not_restarted(world):
    """An API that does not come back is a failure."""
    world.refuses = ["rollout status"]
    world.run("hosting_api")
    same("not restarted", (world.status, world.written), (1, ["chuggy-hosting-api-cloudflare-api-token"]))


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Cloudflare)
server.daemon_threads = True
PORT = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()
tables(load(LAYER))
cases = {name.removeprefix("case_"): case for name, case in list(globals().items()) if name.startswith("case_")}
for name, case in cases.items():
    case(World(name))
for failure in failures:
    print(f"roll-tokens: {failure}", file=sys.stderr)
if failures:
    sys.exit(1)
print(f"roll-tokens: its tables are the tree's, and {len(cases)} cases hold")
