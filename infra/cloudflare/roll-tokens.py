#!/usr/bin/env python3
"""Roll the value of the Cloudflare tokens this directory makes.

    ./roll-tokens.py [<token>...]

A token is named as Terraform names it, `cloudflare_account_token.<token>`;
none named rolls them all. The four readers share one secret, so naming one
rolls the four.

THE RULE: A TOKEN'S LIVE VALUE IS IN THE KEY VAULT, AND IN WHAT READS IT FROM
THERE, ALONE. Terraform's state holds the value a token was made with. This
replaces that value at Cloudflare, which refuses the old one from then on, and
writes the new one into the vault, with the token's own expiry. So it runs
after every apply that makes or replaces a token, and whenever a value is to be
rotated (README.md, "Rolling").

NEVER BEFORE THE APPLY. A state that still manages a token's
`azurerm_key_vault_secret` would write the old value back over a rolled one, so
one that lists any but the endpoint's is refused.

NO VALUE LEAVES THIS PROCESS BUT TO CLOUDFLARE AND THE VAULT. The
administrators' values, the old values and the new are in no argument, no
environment, no file and no output: `az` is given one on its standard input,
and a failed command's error is printed with every value held here blanked.

EVERYTHING THAT CAN BE REFUSED IS REFUSED FIRST: the state, each
administrator, each token, found by its name in its account and active, and
each consumer in the cluster. Then each secret in turn: its tokens are rolled,
it is written, and what reads it is made to read it at once. The first failure
ends the run. A secret is written only once every token in it is rolled, so
until then the vault is as it was. What was rolled is named at the end whatever
happened. What was rolled but not written is dead until it is rolled again, and
so may be a token whose roll had no answer.

Needs `az` signed in and this directory initialised (README.md, "Running it"),
`terraform`, and `kubectl` with the context `chuggy-production`.
tests/roll-tokens.py runs it against fakes.

Exit 0 when all asked for is rolled, written and read; 1 otherwise; 2 for a
token this does not know.
"""

import base64
import hashlib
import http.client
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
VAULT = "chuggy-production-kv"
CONTEXT = "chuggy-production"
API = "api.cloudflare.com"
SYNC_SECONDS = 120
EXPIRY = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")

# Each administrator's account by its name, empty for the one account it sees.
CHUGGY, PERSONAL, COMPANY = (
    "cloudflare-token-admin", "cloudflare-token-admin-personal", "cloudflare-token-admin-company")
ACCOUNTS = {CHUGGY: "Chuggy", PERSONAL: "", COMPANY: ""}

# Each token: its account's administrator, and its name at Cloudflare.
TOKENS = {
    "hosting_api": (CHUGGY, "chuggy-hosting-api"),
    "postgres_backups": (COMPANY, "chuggy-postgres-backup"),
    "cutover": (PERSONAL, "chuggy-cutover"),
    "reader": (CHUGGY, "chuggy-reader"),
    "reader_personal": (PERSONAL, "chuggy-reader"),
    "reader_company": (COMPANY, "chuggy-reader"),
    "reader_company_dns": (COMPANY, "chuggy-reader-dns"),
}
READERS = json.loads((HERE / "readers.json").read_text())

# What is rolled together: the tokens, each vault secret with its content type
# and its text from the tokens' IDs and new values, and what reads it. `synced`
# is an ExternalSecret and the Secret of its name: each vault secret by its
# key there. `restarted` reads that Secret only as it starts.
ROLLS = [
    {
        "tokens": ["hosting_api"],
        "secrets": {
            "chuggy-hosting-api-cloudflare-api-token": (
                "Cloudflare API token: chuggy-hosting-api's value",
                lambda ids, values: values["hosting_api"]),
        },
        "synced": ("chuggy-hosting", "chuggy-hosting-api", {
            "chuggy-hosting-api-cloudflare-api-token": "cloudflare-api-token"}),
        "restarted": "deployment/api",
    },
    {
        "tokens": ["postgres_backups"],
        "secrets": {
            "postgres-backup-r2-access-key-id": (
                "R2 access key ID: the token chuggy-postgres-backup's ID",
                lambda ids, values: ids["postgres_backups"]),
            "postgres-backup-r2-secret-access-key": (
                "R2 secret access key: the SHA-256 of the token chuggy-postgres-backup's value",
                lambda ids, values: hashlib.sha256(values["postgres_backups"].encode()).hexdigest()),
        },
        "synced": ("postgres-backup", "postgres-backup-r2", {
            "postgres-backup-r2-access-key-id": "access-key-id",
            "postgres-backup-r2-secret-access-key": "secret-access-key"}),
    },
    {
        "tokens": ["cutover"],
        "secrets": {
            "cloudflare-token-cutover": (
                "Cloudflare API token chuggy-cutover: cutover/cloudflare.py's CLOUDFLARE_API_TOKEN",
                lambda ids, values: values["cutover"]),
        },
    },
    {
        "tokens": list(READERS["tokens"].values()),
        "secrets": {
            READERS["secret"]: (
                "Cloudflare API tokens: the readers, each keyed by the environment name its provider reads",
                lambda ids, values: json.dumps({key: values[name] for key, name in READERS["tokens"].items()})),
        },
    },
]

# Every value this process holds, blanked in what it prints.
held = set()


class Refused(Exception):
    """Why the run ends. Its text holds no value."""


def run(*command, given=None):
    """A command's output, `given` on its standard input."""
    try:
        result = subprocess.run(command, input=given or "", capture_output=True, text=True)
    except OSError as error:
        raise Refused(f"{command[0]} could not be run: {error.strerror}") from None
    if result.returncode:
        said = result.stderr.strip()
        for value in sorted(held, key=len, reverse=True):
            said = said.replace(value, "***")
        raise Refused(f"`{' '.join(command[:4])} ...` exited {result.returncode}: {said}")
    return result.stdout


def kubectl(namespace, *arguments):
    return run("kubectl", "--context", CONTEXT, "--namespace", namespace, *arguments)


def connection():
    # From an IPv4 address, as the administrators' filters admit no other.
    return http.client.HTTPSConnection(API, timeout=60, source_address=("0.0.0.0", 0))


def cloudflare(administrator, method, path, body=None):
    """An API answer, whole. An error is told by its codes alone."""
    api = connection()
    try:
        api.request(method, "/client/v4" + path, None if body is None else json.dumps(body), {
            "Authorization": f"Bearer {administrator}", "Content-Type": "application/json"})
        response = api.getresponse()
        answer = json.loads(response.read())
    except (OSError, http.client.HTTPException, ValueError) as error:
        raise Refused(f"{method} {path}: no answer: {type(error).__name__}") from None
    finally:
        api.close()
    if response.status != 200 or not isinstance(answer, dict) or answer.get("success") is not True:
        errors = answer.get("errors") if isinstance(answer, dict) else None
        codes = [error.get("code") for error in errors or [] if isinstance(error, dict)]
        raise Refused(f"{method} {path}: HTTP {response.status}, error codes {codes}")
    return answer


def refuse_unapplied_state(names):
    """The state manages no secret this writes, and each token this rolls."""
    managed = run("terraform", f"-chdir={HERE}", "state", "list").split()
    stale = [address for address in managed if address.startswith("azurerm_key_vault_secret.")
             and address != "azurerm_key_vault_secret.postgres_backup_r2_endpoint"]
    if stale:
        raise Refused(f"the state still manages {', '.join(stale)}, and an apply would write the old value back: "
                      "apply this directory first")
    unmade = [name for name in names if f"cloudflare_account_token.{name}" not in managed]
    if unmade:
        raise Refused(f"the state manages no cloudflare_account_token.{unmade[0]}: apply this directory first")


def sign_in(secret):
    """An administrator's value, its account and that account's tokens."""
    value = run("az", "keyvault", "secret", "show", "--vault-name", VAULT, "--name", secret,
                "--query", "value", "--output", "tsv").strip()
    if not value:
        raise Refused(f"the Key Vault's {secret} is empty")
    held.add(value)
    accounts = [account["id"] for account in cloudflare(value, "GET", "/accounts?per_page=50")["result"]
                if ACCOUNTS[secret] in ("", account["name"])]
    if len(accounts) != 1:
        raise Refused(f"{secret} sees {len(accounts)} accounts {ACCOUNTS[secret]}, not one")
    tokens, page = [], 1
    while True:
        answer = cloudflare(value, "GET", f"/accounts/{accounts[0]}/tokens?per_page=50&page={page}")
        tokens += answer["result"]
        if not answer["result"] or page >= (answer.get("result_info") or {}).get("total_pages", page + 1):
            return value, accounts[0], tokens
        page += 1


def find(name, tokens):
    """The one token of a name, active, with an expiry `az` can be given."""
    called = TOKENS[name][1]
    found = [token for token in tokens if token["name"] == called]
    if len(found) != 1:
        raise Refused(f"{name}'s account holds {len(found)} tokens named {called}, not one")
    if found[0].get("status") != "active":
        raise Refused(f"{name} is {found[0].get('status')}, not active")
    if found[0].get("expires_on") and not EXPIRY.fullmatch(found[0]["expires_on"]):
        raise Refused(f"{name}'s expiry is {found[0]['expires_on']}, not a whole UTC second")
    return found[0]


def write(secret, content_type, text, expires):
    held.add(text)
    run("az", "keyvault", "secret", "set", "--vault-name", VAULT, "--name", secret, "--file", "/dev/stdin",
        "--encoding", "utf-8", "--description", content_type, *(["--expires", expires] if expires else []),
        "--output", "none", given=text)


def sync(namespace, name, wanted):
    """Refresh an ExternalSecret, and wait until its Secret holds `wanted`."""
    kubectl(namespace, "annotate", "--overwrite", "externalsecret", name, f"force-sync={time.time_ns()}")
    deadline = time.monotonic() + SYNC_SECONDS
    while True:
        data = json.loads(kubectl(namespace, "get", "secret", name, "--output", "json")).get("data") or {}
        if all(base64.b64decode(data.get(key, "")).decode() == text for key, text in wanted.items()):
            return
        if time.monotonic() > deadline:
            raise Refused(f"the Secret {namespace}/{name} does not hold the new value after {SYNC_SECONDS} seconds")
        time.sleep(2)


def roll(entry, administrators, found, rolled, written):
    values = {}
    for name in entry["tokens"]:
        value, account, _ = administrators[TOKENS[name][0]]
        new = cloudflare(value, "PUT", f"/accounts/{account}/tokens/{found[name]['id']}/value", {})["result"]
        rolled.append(name)
        if not isinstance(new, str) or not new:
            raise Refused(f"{name} was rolled, and the answer holds no value")
        held.add(new)
        values[name] = new
    ids = {name: found[name]["id"] for name in values}
    expires = min((found[name]["expires_on"] for name in values if found[name].get("expires_on")), default=None)
    texts = {secret: text(ids, values) for secret, (_, text) in entry["secrets"].items()}
    for secret, (content_type, _) in entry["secrets"].items():
        write(secret, content_type, texts[secret], expires)
    written += entry["tokens"]
    if "synced" in entry:
        namespace, name, keys = entry["synced"]
        sync(namespace, name, {key: texts[secret] for secret, key in keys.items()})
        if "restarted" in entry:
            kubectl(namespace, "rollout", "restart", entry["restarted"])
            kubectl(namespace, "rollout", "status", entry["restarted"], "--timeout=10m")


def main(asked):
    unknown = sorted(set(asked) - set(TOKENS))
    if unknown:
        print(f"roll-tokens: no token {', '.join(unknown)}; there are {', '.join(TOKENS)}", file=sys.stderr)
        return 2
    entries = [entry for entry in ROLLS if not asked or set(asked) & set(entry["tokens"])]
    names = [name for entry in entries for name in entry["tokens"]]
    rolled, written = [], []
    status = 1
    try:
        refuse_unapplied_state(names)
        administrators = {secret: sign_in(secret) for secret in dict.fromkeys(TOKENS[name][0] for name in names)}
        found = {name: find(name, administrators[TOKENS[name][0]][2]) for name in names}
        for entry in entries:
            if "synced" in entry:
                kubectl(entry["synced"][0], "get", "externalsecret", entry["synced"][1], "--output", "name")
            if "restarted" in entry:
                kubectl(entry["synced"][0], "get", entry["restarted"], "--output", "name")
        for entry in entries:
            roll(entry, administrators, found, rolled, written)
        status = 0
    except Refused as error:
        print(f"roll-tokens: {error}", file=sys.stderr)
    except KeyboardInterrupt:
        print("roll-tokens: interrupted", file=sys.stderr)
    finally:
        print(f"roll-tokens: rolled: {', '.join(rolled) or 'none'}")
        lost = [name for name in rolled if name not in written]
        if lost:
            print(f"roll-tokens: rolled and NOT in the vault, whose value for them is dead: {', '.join(lost)}: "
                  "roll them again", file=sys.stderr)
        left = [name for name in names if name not in rolled]
        if left:
            print(f"roll-tokens: not rolled, or the answer was lost: {', '.join(left)}", file=sys.stderr)
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
