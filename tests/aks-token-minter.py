#!/usr/bin/env python3
"""The AKS token minter's script, run against fakes of what it talks to.

    aks-token-minter.py <minter.py> <tokens.json>

Its `refresh()` is called as its loop calls it, with HTTP answered here: Entra
issues a Key Vault token for the federated assertion, the Key Vault holds the
two App keys this generates, GitHub checks each JWT's signature with the
public key of the App it names and issues a token, and the API server keeps
Secrets by namespace, refusing as the admission policy does a write to a
Secret it did not label. What each case holds:

  - before any namespace exists: nothing is minted, no key is read, every
    token waits RETRY_SECONDS, and nothing raises;
  - once `chuggy-admit` exists: the admit token alone is minted, as the admit
    App, from its key alone, for gdoteof/chuggy-fabric's installation with
    contents and pull requests write, into an Opaque, labelled Secret under
    `token`, and is due again REFRESH_SECONDS on; the others still wait;
  - once `chuggy-publish` exists too: each release token is minted as the
    portal App for its repository alone with contents write;
  - the next round writes a new token over each Secret it made;
  - a Secret of that name made by hand is refused before a token is minted
    for it, and kept;
  - GitHub, the Key Vault or Entra failing fails that round's tokens, which are
    tried again after RETRY_SECONDS, and not the loop;
  - no line it prints carries a token, and an App that is not declared is
    refused at load.
"""

import base64
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import urllib.parse
from contextlib import redirect_stdout
from pathlib import Path

SCRIPT = Path(sys.argv[1])
TOKENS = Path(sys.argv[2])
API = "https://api.test"
VAULT = "https://vault.test/"
AUTHORITY = "https://login.test"
TENANT = "tenant"
ASSERTION = "federated-assertion"
ACCESS = "vault-access-token"
LABEL = {"chuggy.dev/managed-by": "github-app-token"}

spec = importlib.util.spec_from_file_location("minter", SCRIPT)
minter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(minter)
config = minter.load(TOKENS)

failures = []


def refuse(message):
    failures.append(message)


work = Path(tempfile.mkdtemp())
keys, public = {}, {}
for app in config["apps"]:
    private = work / f"{app}.pem"
    subprocess.run(["openssl", "genrsa", "-traditional", "-out", str(private), "2048"], check=True, capture_output=True)
    subprocess.run(["openssl", "rsa", "-in", str(private), "-pubout", "-out", str(work / f"{app}.pub")], check=True, capture_output=True)
    keys[config["apps"][app]["keyVaultSecret"]] = private.read_text()
    public[config["apps"][app]["appId"]] = work / f"{app}.pub"
(work / "federated").write_text(ASSERTION + "\n")
os.environ.update(
    AZURE_FEDERATED_TOKEN_FILE=str(work / "federated"),
    AZURE_AUTHORITY_HOST=AUTHORITY + "/",
    AZURE_TENANT_ID=TENANT,
    AZURE_CLIENT_ID="client",
    KEY_VAULT_URI=VAULT,
)


class World:
    def __init__(self):
        self.namespaces = set()
        self.secrets = {}
        self.minted = []
        self.vault_reads = []
        self.issued = 0
        self.down = set()

    def http(self, method, url, body=None, headers=None, context=None):
        headers = headers or {}
        parsed = urllib.parse.urlsplit(url)
        query = urllib.parse.parse_qs(parsed.query)
        if url.startswith(AUTHORITY):
            return self.entra(url, body)
        if url.startswith(VAULT):
            return self.vault(parsed.path, headers)
        if url.startswith("https://api.github.com/"):
            return self.github(method, parsed.path, body, headers)
        if url.startswith(API):
            if headers.get("Authorization") != "Bearer service-account":
                return 401, b"{}"
            return self.kubernetes(method, parsed.path, json.loads(body), headers, "dryRun" in query)
        raise AssertionError(f"the minter called {url}")

    def entra(self, url, body):
        if "entra" in self.down:
            return 503, b'{"error":"temporarily_unavailable"}'
        form = urllib.parse.parse_qs(body.decode())
        if url != f"{AUTHORITY}/{TENANT}/oauth2/v2.0/token" or form["client_assertion"] != [ASSERTION]:
            return 401, b'{"error":"invalid_client"}'
        if form["scope"] != ["https://vault.azure.net/.default"]:
            refuse(f"the minter asks Entra for {form['scope']}, not the Key Vault")
        return 200, json.dumps({"access_token": ACCESS}).encode()

    def vault(self, path, headers):
        if "vault" in self.down:
            return 500, b'{"error":{"message":"down"}}'
        name = path.rsplit("/", 1)[-1]
        if headers.get("Authorization") != f"Bearer {ACCESS}" or name not in keys:
            return 403, b'{"error":{"message":"forbidden"}}'
        self.vault_reads.append(name)
        return 200, json.dumps({"value": keys[name]}).encode()

    def github(self, method, path, body, headers):
        if "github" in self.down:
            return 500, b'{"message":"Server Error"}'
        jwt = headers["Authorization"].removeprefix("Bearer ")
        header, payload, signature = jwt.split(".")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
        pem = public.get(claims["iss"])
        signed = work / "signature"
        signed.write_bytes(base64.urlsafe_b64decode(signature + "=="))
        verified = pem and subprocess.run(
            ["openssl", "dgst", "-sha256", "-verify", str(pem), "-signature", str(signed)],
            input=f"{header}.{payload}".encode(),
            capture_output=True,
        ).returncode == 0
        if not verified or claims["exp"] - claims["iat"] != 600:
            return 401, b'{"message":"A JSON web token could not be decoded"}'
        self.issued += 1
        token = f"ghs_minted{self.issued:04d}"
        installation = path.split("/")[3]
        self.minted.append((claims["iss"], installation, json.loads(body), token))
        return 201, json.dumps({"token": token, "expires_at": "2026-12-11T13:00:00Z"}).encode()

    def kubernetes(self, method, path, document, headers, dry_run):
        parts = path.split("/")
        namespace = parts[4]
        if namespace not in self.namespaces:
            return 404, json.dumps({"message": f'namespaces "{namespace}" not found'}).encode()
        if method == "POST":
            if headers["Content-Type"] != "application/json":
                return 415, b"{}"
            name = document["metadata"]["name"]
            if (namespace, name) in self.secrets:
                return 409, json.dumps({"message": f'secrets "{name}" already exists'}).encode()
            if not dry_run:
                self.secrets[(namespace, name)] = document
            return 201, json.dumps(document).encode()
        if method == "PATCH" and headers["Content-Type"] == "application/merge-patch+json":
            name = parts[6]
            live = self.secrets.get((namespace, name))
            if live is None:
                return 404, b"{}"
            if live["metadata"].get("labels") != LABEL:
                return 422, b'{"message":"the minter updates a Secret it made, and never one made by hand"}'
            if not dry_run:
                live["data"].update(document.get("data") or {})
            return 200, json.dumps(live).encode()
        return 405, b"{}"


def round_of(world, names=None):
    minter.http = world.http
    minter.service_account = lambda: (API, "service-account", None)
    output = io.StringIO()
    with redirect_stdout(output):
        waits = minter.refresh(config, sorted(names or config["tokens"]))
    printed = output.getvalue()
    for line in printed.splitlines():
        json.loads(line)
    if "ghs_" in printed or ASSERTION in printed or ACCESS in printed or "PRIVATE KEY" in printed:
        refuse(f"the minter printed a credential: {printed}")
    return waits, printed


def secret_token(world, namespace, name):
    secret = world.secrets.get((namespace, name)) or {}
    return base64.b64decode(secret.get("data", {}).get("token", "")).decode() or None


tokens = config["tokens"]
apps = config["apps"]
RETRY, REFRESH = minter.RETRY_SECONDS, minter.REFRESH_SECONDS

# Before any namespace exists.
world = World()
waits, _ = round_of(world)
if waits != dict.fromkeys(tokens, RETRY):
    refuse(f"before its namespace exists a token is due again {waits}, not after {RETRY}s")
if world.minted or world.vault_reads or world.secrets:
    refuse("the minter minted, read a key or wrote a Secret before any namespace existed")

# chuggy-admit alone.
world.namespaces.add("chuggy-admit")
waits, _ = round_of(world)
admit = [name for name, t in tokens.items() if t["namespace"] == "chuggy-admit"]
for name, wait in waits.items():
    if wait != (REFRESH if name in admit else RETRY):
        refuse(f"once chuggy-admit exists, {name} is due again after {wait}s")
if world.vault_reads != [apps["admit"]["keyVaultSecret"]]:
    refuse(f"minting the admit token read {world.vault_reads}, not the admit App's key alone")
for name in admit:
    t = tokens[name]
    secret = world.secrets.get((t["namespace"], t["secretName"]))
    if not secret or secret["type"] != "Opaque" or secret["metadata"]["labels"] != LABEL or set(secret["data"]) != {"token"}:
        refuse(f"{name} is not an Opaque, labelled Secret carrying `token` alone: {secret}")
if [(iss, inst, body) for iss, inst, body, _ in world.minted] != [
    (
        apps["admit"]["appId"],
        "179948481",
        {"repositories": ["chuggy-fabric"], "permissions": {"contents": "write", "pull_requests": "write"}},
    )
]:
    refuse(f"the admit token was asked of GitHub as {world.minted}")
if secret_token(world, "chuggy-admit", "chuggy-admit-token") != world.minted[-1][3]:
    refuse("the admit Secret does not carry the token GitHub issued")

# chuggy-publish too.
world.namespaces.add("chuggy-publish")
world.minted.clear()
world.vault_reads.clear()
waits, _ = round_of(world)
if waits != dict.fromkeys(tokens, REFRESH):
    refuse(f"with every namespace there, the tokens are due again {waits}")
if sorted(world.vault_reads) != sorted(a["keyVaultSecret"] for a in apps.values()):
    refuse(f"a round read {world.vault_reads}, not each App's key once")
asked = {body["repositories"][0]: (iss, inst, body["permissions"]) for iss, inst, body, _ in world.minted}
for name, t in tokens.items():
    if asked.get(t["repository"]) != (apps[t["app"]]["appId"], t["installationId"], t["permissions"]):
        refuse(f"{name} was asked of GitHub as {asked.get(t['repository'])}")
    if secret_token(world, t["namespace"], t["secretName"]) is None:
        refuse(f"{name} was not written")

# The next round writes over what it made.
before = {name: secret_token(world, t["namespace"], t["secretName"]) for name, t in tokens.items()}
round_of(world)
for name, t in tokens.items():
    now = secret_token(world, t["namespace"], t["secretName"])
    if now == before[name] or now is None:
        refuse(f"the next round did not write a new token over {name}")

# A Secret made by hand.
hand = World()
hand.namespaces.update({"chuggy-admit", "chuggy-publish"})
hand.secrets[("chuggy-publish", "chuggy-contract-publish-token")] = {
    "type": "Opaque",
    "metadata": {"name": "chuggy-contract-publish-token", "labels": {}},
    "data": {"token": base64.b64encode(b"by hand").decode()},
}
waits, printed = round_of(hand)
if waits["contract-publish"] != REFRESH or "refused" not in printed:
    refuse(f"a Secret made by hand is due again after {waits['contract-publish']}s, and logged {printed}")
if secret_token(hand, "chuggy-publish", "chuggy-contract-publish-token") != "by hand":
    refuse("a Secret made by hand was replaced")
if "chuggy" in {body["repositories"][0] for _, _, body, _ in hand.minted}:
    refuse("a token was minted for a Secret the minter may not write")

# What it depends on, failing.
for down in ("github", "vault", "entra"):
    broken = World()
    broken.namespaces.update({"chuggy-admit", "chuggy-publish"})
    broken.down.add(down)
    try:
        waits, printed = round_of(broken)
    except Exception as error:  # noqa: BLE001
        refuse(f"with {down} down, a round raised {error!r}")
        continue
    if waits != dict.fromkeys(tokens, RETRY) or broken.secrets:
        refuse(f"with {down} down, the tokens are due again {waits} and {len(broken.secrets)} written")

# An App that is not declared.
undeclared = work / "undeclared.json"
undeclared.write_text(json.dumps({"apps": {}, "tokens": {"x": {"app": "portal"}}}))
try:
    minter.load(undeclared)
    refuse("a token naming an undeclared App is loaded")
except SystemExit:
    pass

for failure in failures:
    print(f"aks-token-minter: {failure}", file=sys.stderr)
if failures:
    sys.exit(1)
print(f"aks-token-minter: {len(tokens)} tokens, every case held")
