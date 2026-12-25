#!/usr/bin/env python3
"""Run a program with the Cloudflare readers in its environment.

    KEY_VAULT_URI=<address> python3 -I -B readers.py <program> [argument...]

The nightly plan of infra/cloudflare runs plan.sh through this (plan.yaml). The
readers are the Key Vault secret `cloudflare-token-readers`, a JSON object
keyed by the environment name each provider reads its token from
(infra/cloudflare/readers.json). This reads it as the pod's workload identity and
becomes the program, with those names added to its own environment.

THE TOKENS REACH THE PROGRAM'S ENVIRONMENT AND NOWHERE ELSE: no Kubernetes
Secret, no file and no argument. The names are printed, and no value is, an
error included.

A KEY'S SHAPE IS HELD, because a key becomes a variable of a process that holds
Azure's token: a `PATH` or `LD_PRELOAD` in the object would choose what runs,
and an `ARM_` name whom Terraform signs in to Azure as. So each key is
CLOUDFLARE_API_TOKEN or a token's TF_VAR_, and an object with any other key, or
without CLOUDFLARE_API_TOKEN, which the default provider reads, runs nothing. A
provider infra/cloudflare gains brings its key with it and changes nothing
here.

Stdlib only: the image is python's own.

Exit 1, running nothing, where the readers could not be read or are not that;
otherwise the program's own exit.
"""

import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

SECRET = "cloudflare-token-readers"
DEFAULT = "CLOUDFLARE_API_TOKEN"
KEY = re.compile(DEFAULT + r"|TF_VAR_[a-z][a-z0-9_]*_token(?:_admin)?")
VAULT_SCOPE = "https://vault.azure.net/.default"
VAULT_API_VERSION = "7.4"
TIMEOUT_SECONDS = 60


class Refused(Exception):
    """Readers this does not run a program with. Its text holds no value."""


def setting(name):
    value = os.environ.get(name)
    if not value:
        raise Refused(f"{name} is unset or empty")
    return value


def answer(who, url, data=None, headers=None):
    """The JSON object a request is answered with."""
    try:
        with urllib.request.urlopen(
            urllib.request.Request(url, data=data, headers=headers or {}), timeout=TIMEOUT_SECONDS
        ) as response:
            body = response.read()
    except urllib.error.HTTPError as error:
        # An error's answer says which grant is missing, and holds no secret.
        raise Refused(f"{who} answered {error.code}: {error.read()[:500]!r}") from None
    except (OSError, http.client.HTTPException) as error:
        raise Refused(f"{who} could not be reached: {type(error).__name__}") from None
    try:
        parsed = json.loads(body)
    except (ValueError, RecursionError):
        parsed = None
    if not isinstance(parsed, dict):
        raise Refused(f"{who} answered no JSON object")
    return parsed


def text(who, parsed, name):
    value = parsed.get(name)
    if not isinstance(value, str) or not value:
        raise Refused(f"{who} answered no {name}")
    return value


def vault_token():
    """An access token for Key Vault, for the federated credential the workload
    identity webhook mounts."""
    with open(setting("AZURE_FEDERATED_TOKEN_FILE")) as file:
        assertion = file.read().strip()
    form = urllib.parse.urlencode(
        {
            "grant_type": "client_credentials",
            "client_id": setting("AZURE_CLIENT_ID"),
            "scope": VAULT_SCOPE,
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "client_assertion": assertion,
        }
    ).encode()
    url = f"{setting('AZURE_AUTHORITY_HOST').rstrip('/')}/{setting('AZURE_TENANT_ID')}/oauth2/v2.0/token"
    return text("Entra", answer("Entra", url, form), "access_token")


def read_readers():
    """The readers, each by the environment name it is read from."""
    url = f"{setting('KEY_VAULT_URI').rstrip('/')}/secrets/{SECRET}?api-version={VAULT_API_VERSION}"
    value = text("Key Vault", answer("Key Vault", url, headers={"Authorization": f"Bearer {vault_token()}"}), "value")
    try:
        readers = json.loads(value)
    except (ValueError, RecursionError):
        raise Refused(f"{SECRET} is not JSON") from None
    if not isinstance(readers, dict):
        raise Refused(f"{SECRET} is not a JSON object")
    for name, token in readers.items():
        # The key itself is not printed: in an object written inside out it is
        # a token.
        if not KEY.fullmatch(name):
            raise Refused(f"{SECRET} has a key that is neither {DEFAULT} nor a token's TF_VAR_")
        if not isinstance(token, str) or not token:
            raise Refused(f"{SECRET}'s {name} is not a string, or is empty")
    if DEFAULT not in readers:
        raise Refused(f"{SECRET} has no {DEFAULT}")
    return readers


def main():
    if len(sys.argv) < 2:
        print("readers: no program to run", file=sys.stderr)
        return 1
    try:
        readers = read_readers()
        print(f"readers: {' '.join(sorted(readers))}", flush=True)
        os.execvpe(sys.argv[1], sys.argv[1:], dict(os.environ, **readers))
    except (Refused, OSError) as error:
        print(f"readers: nothing is run: {error}", file=sys.stderr)
    except ValueError as error:
        # Its text may quote what it refused, a token among it.
        print(f"readers: nothing is run: {type(error).__name__}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
