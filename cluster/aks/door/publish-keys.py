"""Publish the door's public keys at Hydra, and see them published.

    publish-keys.py <public set> <Hydra admin URL> <Hydra public URL>

The set is a JSON Web Key Set of public keys: each key carries `kty`, `kid`,
`use`, `alg`, `n` and `e`, and nothing else, so nothing private reaches Hydra.
It is PUT whole at <admin>/admin/keys/chuggy.door, which replaces whatever
set of that name Hydra holds: one Hydra made itself, before this ran, is
replaced. Then Hydra's set of that name has to be exactly these keys, and its
public JWKS, <public>/.well-known/jwks.json, which publishes `chuggy.door`
beside its own sets, has to carry each of them and no key with a private
member.

Exit 0 when it does, 1 when it does not, and 2 on a set that is not one to
publish, before anything is sent.
"""

import json
import sys
import urllib.error
import urllib.request

SET = "chuggy.door"
PUBLIC_MEMBERS = {"kty", "kid", "use", "alg", "n", "e"}
# What RFC 7518 makes private in an RSA, EC or symmetric key.
PRIVATE_MEMBERS = {"d", "p", "q", "dp", "dq", "qi", "oth", "k"}


def call(method, url, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, None


def main(path, admin, public):
    with open(path) as file:
        keys = (json.load(file) or {}).get("keys")
    if not isinstance(keys, list) or not keys:
        print(f"{path} holds no keys", file=sys.stderr)
        return 2
    for key in keys:
        if not isinstance(key, dict) or set(key) - PUBLIC_MEMBERS or not key.get("kid"):
            print(f"{path} holds a key that is not public members alone with a kid", file=sys.stderr)
            return 2
    kids = sorted(key["kid"] for key in keys)

    status, _ = call("PUT", f"{admin}/admin/keys/{SET}", {"keys": keys})
    if status != 200:
        print(f"Hydra answered the PUT of {SET} with {status}", file=sys.stderr)
        return 1
    status, held = call("GET", f"{admin}/admin/keys/{SET}")
    held = sorted(k.get("kid") for k in (held or {}).get("keys") or [])
    if status != 200 or held != kids:
        print(f"Hydra holds {SET} as {held} ({status}), not {kids}", file=sys.stderr)
        return 1
    status, published = call("GET", f"{public}/.well-known/jwks.json")
    published = (published or {}).get("keys") or []
    missing = set(kids) - {k.get("kid") for k in published}
    if status != 200 or missing:
        print(f"Hydra's JWKS ({status}) does not carry {sorted(missing)}", file=sys.stderr)
        return 1
    for key in published:
        if PRIVATE_MEMBERS & set(key):
            print(f"Hydra's JWKS publishes {key.get('kid')} with a private member", file=sys.stderr)
            return 1
    print(f"{SET}: {', '.join(kids)} published")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
