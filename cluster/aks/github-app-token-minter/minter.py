#!/usr/bin/env python3
"""The GitHub App token minter (README.md, "GitHub App tokens").

What modules/github-app-token.nix does on gtr's host, in a pod: for each entry
of tokens.json, an installation token for one repository with the permissions
the entry names, minted from its App's private key and written into the
Secret the entry names, under the key `token`, labelled as the host labels
what it manages.

THE KEYS ARE READ FROM THE KEY VAULT, as the identity Terraform federates with
the service account `minter` in `github-app-token-minter`, at each refresh, and
are never written anywhere: openssl reads the key it signs with from a pipe.

A TOKEN LIVES AN HOUR, GitHub's and not this script's to choose. Each is
written again REFRESH_SECONDS after it was last written, so a pod reading it
holds one with at least half an hour left; one that could not be written is
tried again after RETRY_SECONDS.

A NAMESPACE THAT DOES NOT EXIST YET IS WAITED FOR. Before minting, the write
is tried as a dry run: a namespace that is not there is tried again after
RETRY_SECONDS, and no token is minted for it. A Secret this did not make is
refused by the admission policy beside it and is never replaced, as the host
refuses one.

No token is ever printed. Each event is one JSON line.

Stdlib and openssl only: the image is python's own.
"""

import base64
import json
import os
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# Beside this script, in the ConfigMap the pod mounts.
CONFIG = "/opt/github-app-token-minter/tokens.json"
SERVICE_ACCOUNT = "/var/run/secrets/kubernetes.io/serviceaccount"
GITHUB = "https://api.github.com"
VAULT_SCOPE = "https://vault.azure.net/.default"
VAULT_API_VERSION = "7.4"
LABELS = {"chuggy.dev/managed-by": "github-app-token"}
KEY = "token"
# As the host's timer and its retry: a token lives an hour.
REFRESH_SECONDS = 30 * 60
RETRY_SECONDS = 120
# The App's JWT, as the host signs it: backdated a minute for clock skew, and
# under GitHub's ten-minute limit.
JWT_BACKDATE_SECONDS = 60
JWT_SECONDS = 540
TIMEOUT_SECONDS = 60

WRITTEN, NO_NAMESPACE, REFUSED = "written", "no namespace", "refused"


class Failure(Exception):
    """A step that did not do what it was asked, worth trying again."""


def log(**event):
    print(json.dumps(event), flush=True)


# --- HTTP -------------------------------------------------------------------


def http(method, url, body=None, headers=None, context=None):
    """The status and body a request answers, an HTTP error's included."""
    request = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS, context=context) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def answer(status, body):
    try:
        return json.loads(body or b"{}")
    except ValueError:
        return {}


def why(status, body):
    """What an error answer says, without echoing anything it was sent."""
    parsed = answer(status, body)
    return f"{status}: {parsed.get('message') or parsed.get('error_description') or parsed.get('error') or ''}"[:500]


# --- Azure ------------------------------------------------------------------


def azure_token():
    """An access token for Key Vault, for the federated credential the
    workload identity webhook mounts."""
    with open(os.environ["AZURE_FEDERATED_TOKEN_FILE"]) as file:
        assertion = file.read().strip()
    authority = os.environ["AZURE_AUTHORITY_HOST"].rstrip("/")
    form = urllib.parse.urlencode(
        {
            "grant_type": "client_credentials",
            "client_id": os.environ["AZURE_CLIENT_ID"],
            "scope": VAULT_SCOPE,
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "client_assertion": assertion,
        }
    ).encode()
    status, body = http(
        "POST",
        f"{authority}/{os.environ['AZURE_TENANT_ID']}/oauth2/v2.0/token",
        form,
        {"Content-Type": "application/x-www-form-urlencoded"},
    )
    if status != 200:
        raise Failure(f"Entra answered {why(status, body)}")
    return answer(status, body)["access_token"]


def app_key(name, access_token):
    """The Key Vault secret `name`, an App's private key."""
    vault = os.environ["KEY_VAULT_URI"].rstrip("/")
    status, body = http(
        "GET",
        f"{vault}/secrets/{name}?api-version={VAULT_API_VERSION}",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if status != 200:
        raise Failure(f"Key Vault answered {why(status, body)} for {name}")
    return answer(status, body)["value"].encode()


# --- GitHub -----------------------------------------------------------------


def base64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def sign(unsigned, key):
    """RS256 of `unsigned`, by openssl, which reads the key from a pipe."""
    read, write = os.pipe()
    try:
        os.write(write, key)
        os.close(write)
        write = None
        result = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", f"/dev/fd/{read}"],
            input=unsigned,
            pass_fds=(read,),
            capture_output=True,
            timeout=TIMEOUT_SECONDS,
        )
    finally:
        os.close(read)
        if write is not None:
            os.close(write)
    if result.returncode != 0:
        raise Failure(f"openssl could not sign: {result.stderr.decode(errors='replace').strip()[:300]}")
    return result.stdout


def app_jwt(app_id, key, now):
    header = base64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = base64url(
        json.dumps(
            {"iat": now - JWT_BACKDATE_SECONDS, "exp": now + JWT_SECONDS, "iss": app_id},
            separators=(",", ":"),
        ).encode()
    )
    unsigned = f"{header}.{payload}"
    return f"{unsigned}.{base64url(sign(unsigned.encode(), key))}"


def installation_token(app_id, key, entry):
    """A token of the entry's installation, for its repository alone, with its
    permissions alone."""
    request = {"repositories": [entry["repository"]], "permissions": entry["permissions"]}
    status, body = http(
        "POST",
        f"{GITHUB}/app/installations/{entry['installationId']}/access_tokens",
        json.dumps(request).encode(),
        {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {app_jwt(app_id, key, int(time.time()))}",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "chuggy-github-app-token-minter",
        },
    )
    if status != 201:
        raise Failure(f"GitHub answered {why(status, body)}")
    token = answer(status, body).get("token")
    if not isinstance(token, str) or not token:
        raise Failure("GitHub answered no token")
    return token


# --- Kubernetes -------------------------------------------------------------


def service_account():
    """The API server's address, this pod's token for it and its CA."""
    host = os.environ["KUBERNETES_SERVICE_HOST"]
    host = f"[{host}]" if ":" in host else host
    with open(f"{SERVICE_ACCOUNT}/token") as file:
        token = file.read().strip()
    context = ssl.create_default_context(cafile=f"{SERVICE_ACCOUNT}/ca.crt")
    # Trusting the cluster's CA alone, and checking the name, as Kubernetes'
    # own clients do; not holding its certificates to RFC 5280's letter, as
    # Python's default since 3.13 does and those clients do not.
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return f"https://{host}:{os.environ['KUBERNETES_SERVICE_PORT']}", token, context


def kube(method, path, document, content_type, dry_run):
    base, token, context = service_account()
    query = "?fieldManager=github-app-token-minter" + ("&dryRun=All" if dry_run else "")
    return http(
        method,
        f"{base}{path}{query}",
        json.dumps(document).encode(),
        {"Authorization": f"Bearer {token}", "Content-Type": content_type, "Accept": "application/json"},
        context,
    )


def write(entry, token, dry_run=False):
    """Create the entry's Secret, or update the one this made before.

    WRITTEN, NO_NAMESPACE, or REFUSED with what refused it. The rights it
    writes with are create on Secrets and patch on its Secrets' names; the
    admission policy beside it holds both to its namespaces, and a patch to a
    Secret it labelled."""
    namespace, name = entry["namespace"], entry["secretName"]
    data = {KEY: base64.b64encode(token.encode()).decode()} if token is not None else {}
    secret = {
        "apiVersion": "v1",
        "kind": "Secret",
        "type": "Opaque",
        "metadata": {"name": name, "namespace": namespace, "labels": LABELS},
        "data": data,
    }
    status, body = kube("POST", f"/api/v1/namespaces/{namespace}/secrets", secret, "application/json", dry_run)
    if status == 201:
        return WRITTEN, None
    if status == 404:
        return NO_NAMESPACE, None
    if status != 409:
        return classify(status, body)
    patch = {"metadata": {"labels": LABELS}, "data": data}
    status, body = kube(
        "PATCH", f"/api/v1/namespaces/{namespace}/secrets/{name}", patch, "application/merge-patch+json", dry_run
    )
    if status == 200:
        return WRITTEN, None
    return classify(status, body)


def classify(status, body):
    if status in (400, 403, 422):
        return REFUSED, why(status, body)
    raise Failure(f"the API server answered {why(status, body)}")


# --- the loop ---------------------------------------------------------------


def load(path):
    with open(path) as file:
        config = json.load(file)
    for name, entry in config["tokens"].items():
        if entry["app"] not in config["apps"]:
            raise SystemExit(f"{path}: token {name} names the App {entry['app']}, which is not declared")
    return config


def refresh(config, names):
    """Write each named token, and return the seconds until each is due
    again."""
    waits = {}
    access_token, keys = None, {}
    for name in names:
        entry = config["tokens"][name]
        where = {"token": name, "namespace": entry["namespace"], "secret": entry["secretName"]}
        try:
            outcome, reason = write(entry, None, dry_run=True)
            if outcome == WRITTEN:
                app = config["apps"][entry["app"]]
                if entry["app"] not in keys:
                    access_token = access_token or azure_token()
                    keys[entry["app"]] = app_key(app["keyVaultSecret"], access_token)
                outcome, reason = write(entry, installation_token(app["appId"], keys[entry["app"]], entry))
        # Any error is this token's for this round, and never the loop's: a
        # minter that exits restarts into the same error, and stops the others.
        except Exception as error:  # noqa: BLE001
            waits[name] = RETRY_SECONDS
            log(event="failed", detail=f"{type(error).__name__}: {error}", retry_in=RETRY_SECONDS, **where)
            continue
        if outcome == WRITTEN:
            waits[name] = REFRESH_SECONDS
            log(event="written", next_in=REFRESH_SECONDS, **where)
        elif outcome == NO_NAMESPACE:
            waits[name] = RETRY_SECONDS
            log(event="waiting for the namespace", retry_in=RETRY_SECONDS, **where)
        else:
            waits[name] = REFRESH_SECONDS
            log(event="refused", detail=reason, retry_in=REFRESH_SECONDS, **where)
    return waits


def main():
    config = load(os.environ.get("TOKENS", CONFIG))
    due = dict.fromkeys(config["tokens"], 0.0)
    while True:
        now = time.monotonic()
        ready = sorted(name for name, at in due.items() if at <= now)
        if ready:
            for name, wait in refresh(config, ready).items():
                due[name] = time.monotonic() + wait
        time.sleep(max(1.0, min(due.values()) - time.monotonic()))


if __name__ == "__main__":
    sys.exit(main())
