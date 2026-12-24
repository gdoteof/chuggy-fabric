"""Keep the key of Hydra's client `chug-events`, and its public half there.

    chug-events-key.py <client definition> <Hydra admin URL> <API server URL> <service account directory>

The Secret `chug-events-key` in `chug` holds the key under `key.json`: a P-256
private key as a JWK, its `kid` the RFC 7638 thumbprint. Where the API server
answers 404 for it, and on no other answer, a key is made and the Secret
created. A Secret that exists is never written: a creation answered 409 lost to
another's, whose key is read. The definition, with the public half as its
`jwks`, is then declared at Hydra by declare-client.py, which is beside this.

A Secret whose `key.json` is not exactly the JWK this would write for its `d`,
or any other answer, exits 1 before Hydra is asked anything.

NO PRIVATE MEMBER LEAVES THIS PROCESS but in the Secret and down a pipe to
openssl, which is given no argument or variable carrying one. No answer is
printed, nor what an unexpected exception says.

Stdlib and openssl only: the image is python's own.
"""

import base64
import hashlib
import importlib.util
import json
import secrets
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

NAMESPACE, SECRET, KEY = "chug", "chug-events-key", "key.json"
# The order of P-256's group: a private key is from 1 to one less than this.
ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
# An RFC 5915 ECPrivateKey on P-256 without its public key, around the 32 bytes.
PRIVATE_DER = bytes.fromhex("30310201010420"), bytes.fromhex("a00a06082a8648ce3d030107")
# An RFC 5480 SubjectPublicKeyInfo on P-256, before the 64 bytes of x and y.
PUBLIC_DER = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d03010703420004")


class Failure(Exception):
    """What stopped the run, in words that carry no answer and no key."""


# --- the key ----------------------------------------------------------------


def base64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def private_jwk(d):
    """The JWK of the private key whose 32 bytes are `d`."""
    if len(d) != 32 or not 0 < int.from_bytes(d) < ORDER:
        raise Failure("the key is not a P-256 private key")
    before, after = PRIVATE_DER
    result = subprocess.run(
        ["openssl", "ec", "-inform", "DER", "-pubout", "-outform", "DER"],
        input=before + d + after,
        capture_output=True,
        timeout=60,
    )
    point = result.stdout.removeprefix(PUBLIC_DER)
    if result.returncode != 0 or len(point) != 64 or len(result.stdout) != len(PUBLIC_DER) + 64:
        raise Failure(f"openssl derived no P-256 public key, and exited {result.returncode}")
    public = {"crv": "P-256", "kty": "EC", "x": base64url(point[:32]), "y": base64url(point[32:])}
    # RFC 7638: the required members alone, in this order, with no whitespace.
    thumbprint = hashlib.sha256(json.dumps(public, separators=(",", ":")).encode()).digest()
    return {**public, "d": base64url(d), "kid": base64url(thumbprint), "alg": "ES256", "use": "sig"}


def new_key():
    return private_jwk((secrets.randbelow(ORDER - 1) + 1).to_bytes(32))


def stored_key(secret):
    """The key a Secret holds, where it is one this would have written."""
    try:
        held = json.loads(base64.b64decode(secret["data"][KEY]))
        d = base64.urlsafe_b64decode(held["d"] + "=")
    except (KeyError, TypeError, ValueError):
        raise Failure(f"Secret {NAMESPACE}/{SECRET} holds no JWK under {KEY}") from None
    if private_jwk(d) != held:
        raise Failure(f"Secret {NAMESPACE}/{SECRET} holds another JWK than its private key's")
    return held


# --- the Secret -------------------------------------------------------------


def kubernetes(server, account):
    """A function that asks the API server as the pod's service account."""
    token = Path(account, "token").read_text().strip()
    context = ssl.create_default_context(cafile=str(Path(account, "ca.crt")))
    # Trusting the cluster's CA alone, and checking the name, as Kubernetes'
    # own clients do; not holding its certificates to RFC 5280's letter, as
    # Python's default since 3.13 does and those clients do not.
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT

    def ask(method, path, body=None):
        request = urllib.request.Request(
            f"{server}{path}",
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30, context=context) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, None

    return ask


def kept_key(ask):
    """The key the Secret holds, made and created where there is no Secret."""
    path = f"/api/v1/namespaces/{NAMESPACE}/secrets"
    status, secret = ask("GET", f"{path}/{SECRET}")
    if status == 404:
        key = new_key()
        status, _ = ask("POST", path, {
            "apiVersion": "v1",
            "kind": "Secret",
            "type": "Opaque",
            "metadata": {"name": SECRET, "namespace": NAMESPACE},
            "data": {KEY: base64.b64encode(json.dumps(key).encode()).decode()},
        })
        if status == 201:
            print(f"Secret {NAMESPACE}/{SECRET}: created, key {key['kid']}")
            return key
        if status != 409:
            raise Failure(f"the API server answered {status}, and Secret {NAMESPACE}/{SECRET} is not created")
        status, secret = ask("GET", f"{path}/{SECRET}")
    if status != 200:
        raise Failure(f"the API server answered {status}, and Secret {NAMESPACE}/{SECRET} is not read")
    return stored_key(secret)


# --- the client -------------------------------------------------------------


def declare_client():
    """declare-client.py, whose name no import statement takes."""
    spec = importlib.util.spec_from_file_location("declare_client", Path(__file__).with_name("declare-client.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(definition, admin, server, account):
    try:
        key = kept_key(kubernetes(server, account))
        public = {member: value for member, value in key.items() if member != "d"}
        declared = {**json.loads(Path(definition).read_text()), "jwks": {"keys": [public]}}
        return declare_client().declare(declared, admin)
    except Failure as failure:
        print(failure, file=sys.stderr)
    except Exception as error:  # noqa: BLE001
        print(f"the run stopped at {type(error).__name__}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:5]))
