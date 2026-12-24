"""Keep four test people at Kratos, and their passwords in one Secret.

    test-people.py <Kratos admin URL> <API server URL> <service account directory>

The Secret `chug-test-people` in `chug` holds under `people.json` a list of
PEOPLE below, each its `email`, `password` and `id`, Kratos's identity id. They
are ordinary accounts, and nothing here gives one more than its verified
address and its password.

THE ACCOUNTS COME FIRST, THE SECRET SECOND, THE PASSWORDS LAST, because the
Secret is only ever created and an id is known only once its account is made.
Where the API server answers 404 for the Secret, and on no other answer, four
passwords are drawn, each account is found, or made with its password, and the
Secret is created with the ids and the passwords. Then, and on every run that
finds a Secret, each account is held to what the Secret says. So a run stopped
before the Secret leaves accounts whose passwords nobody has, which the next
run finds and gives new ones; and a run stopped after it leaves a Secret whose
ids are already true, which the next run makes true of the passwords. A
creation answered 409 lost to another run's, whose Secret is followed.

AN ACCOUNT MISSING WHILE THE SECRET IS THERE is made with the Secret's password.
Kratos chooses its id, so the Secret can no longer be true: the run says who and
what to do, and exits 1, as each does until the Secret is deleted.

A PASSWORD IS CHECKED AGAINST ITS HASH, which Kratos's admin API returns, and
not by signing in, which would leave a session on every run. The hash is bcrypt,
which Python has not and libcrypt has: Debian's perl-base needs libcrypt.so.1,
so python's own image carries it. A hash of another kind stops that person's
part of the run, rather than have the password set again each time.

A PASSWORD IS SET BY `PUT`. Kratos v26.2.0 answers 200 to a JSON patch of one
and does not hash it, so the old password still signs in. No session is ended.

IT WRITES TO NOBODY ELSE: only to an identity that is the one Kratos finds by an
address of PEOPLE's and whose trait is that address, letter for letter.

NO PASSWORD LEAVES THIS PROCESS but in the Secret and in a request's body to
Kratos. No answer is printed, nor what an unexpected exception says.
"""

import base64
import ctypes
import hmac
import json
import re
import secrets
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

NAMESPACE, SECRET, KEY = "chug", "chug-test-people", "people.json"
PEOPLE = ("owner-one@test.invalid", "member-one@test.invalid", "owner-two@test.invalid", "nobody@test.invalid")
# What secrets.token_urlsafe(32) gives, inside the 72 bytes bcrypt reads.
PASSWORD = re.compile(r"[A-Za-z0-9_-]{43}")
ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")

LIBCRYPT = ctypes.CDLL("libcrypt.so.1")
LIBCRYPT.crypt.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
LIBCRYPT.crypt.restype = ctypes.c_char_p


class Failure(Exception):
    """What stopped the run, in words that carry no answer and no password."""


def caller(server, headers=None, context=None):
    """A function that asks `server`, and returns the status and the answer."""

    def ask(method, path, body=None):
        request = urllib.request.Request(
            f"{server}{path}",
            data=None if body is None else json.dumps(body).encode(),
            method=method,
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        try:
            with urllib.request.urlopen(request, timeout=30, context=context) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, None

    return ask


# --- the accounts -----------------------------------------------------------


def found(kratos, email):
    """The one account of `email`, its password's hash with it, or None."""
    query = urllib.parse.urlencode({"credentials_identifier": email, "include_credential": "password"})
    status, accounts = kratos("GET", f"/admin/identities?{query}")
    if status != 200:
        raise Failure(f"{email}: Kratos answered {status}, and the account is not read")
    if not accounts:
        return None
    if len(accounts) != 1 or accounts[0]["traits"] != {"email": email}:
        raise Failure(f"{email}: Kratos finds {len(accounts)} by this address, not one whose trait it is; none is written to")
    return accounts[0]


def made(kratos, email, password):
    status, account = kratos("POST", "/admin/identities", {
        "schema_id": "default",
        "traits": {"email": email},
        "credentials": {"password": {"config": {"password": password}}},
        "verifiable_addresses": [{"value": email, "via": "email", "verified": True, "status": "completed"}],
    })
    if status != 201:
        raise Failure(f"{email}: Kratos answered {status}, and the account is not made")
    print(f"{email}: made")
    return account


def signs_in(email, password, account):
    """Whether `password` is the account's, by its hash."""
    hashed = account["credentials"].get("password", {}).get("config", {}).get("hashed_password")
    if not hashed:
        return False
    if not hashed.startswith("$2"):
        raise Failure(f"{email}: Kratos keeps the password as another hash than bcrypt, which this cannot check")
    return hmac.compare_digest(LIBCRYPT.crypt(password.encode(), hashed.encode()) or b"", hashed.encode())


def hold(kratos, person):
    """Make the account of `person` what the Secret says, writing only what differs."""
    email, password = person["email"], person["password"]
    account = found(kratos, email) or made(kratos, email, password)
    if account["id"] != person["id"]:
        raise Failure(
            f"{email}: Kratos's id for this account is {account['id']}, and Secret {NAMESPACE}/{SECRET} says "
            f"{person['id']}, which it can no longer be. Delete the Secret, and the next run writes one with this "
            "id and a new password for each of the four"
        )
    path = f"/admin/identities/{account['id']}"
    if account["state"] != "active" or not signs_in(email, password, account):
        # A PUT replaces the account, so what it is not to change goes with it.
        kept = {k: account[k] for k in ("schema_id", "traits", "metadata_public", "metadata_admin", "external_id") if k in account}
        status, _ = kratos("PUT", path, {
            **kept, "state": "active", "credentials": {"password": {"config": {"password": password}}},
        })
        if status != 200:
            raise Failure(f"{email}: Kratos answered {status}, and the password is not set")
        print(f"{email}: password set")
    for number, address in enumerate(account["verifiable_addresses"]):
        if address["value"] == email and not address["verified"]:
            status, _ = kratos("PATCH", path, [
                {"op": "replace", "path": f"/verifiable_addresses/{number}/verified", "value": True},
                {"op": "replace", "path": f"/verifiable_addresses/{number}/status", "value": "completed"},
            ])
            if status != 200:
                raise Failure(f"{email}: Kratos answered {status}, and the address is not verified")
            print(f"{email}: address verified")


# --- the Secret -------------------------------------------------------------


def kubernetes(server, account):
    """A function that asks the API server as the pod's service account."""
    context = ssl.create_default_context(cafile=str(Path(account, "ca.crt")))
    # As chug-events-key.py: the cluster's CA alone, and the name, but not
    # RFC 5280's letter, which the cluster's certificates do not keep.
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    token = Path(account, "token").read_text().strip()
    return caller(server, {"Authorization": f"Bearer {token}"}, context)


def stored(secret):
    """The people a Secret holds, where it is one this would have written."""
    try:
        people = json.loads(base64.b64decode(secret["data"][KEY]))
        written = [person["email"] for person in people] == list(PEOPLE) and all(
            set(person) == {"email", "password", "id"}
            and PASSWORD.fullmatch(person["password"])
            and ID.fullmatch(person["id"])
            for person in people
        )
    except (KeyError, TypeError, ValueError):
        written = False
    if not written:
        raise Failure(f"Secret {NAMESPACE}/{SECRET} does not hold the four people under {KEY} as this writes them")
    return people


def kept_people(api, kratos):
    """The people the Secret holds, found or made and the Secret created where there is none."""
    path = f"/api/v1/namespaces/{NAMESPACE}/secrets"
    status, secret = api("GET", f"{path}/{SECRET}")
    if status == 404:
        people = []
        for email in PEOPLE:
            password = secrets.token_urlsafe(32)
            account = found(kratos, email) or made(kratos, email, password)
            people.append({"email": email, "password": password, "id": account["id"]})
        status, _ = api("POST", path, {
            "apiVersion": "v1",
            "kind": "Secret",
            "type": "Opaque",
            "metadata": {"name": SECRET, "namespace": NAMESPACE},
            "data": {KEY: base64.b64encode(json.dumps(people).encode()).decode()},
        })
        if status == 201:
            print(f"Secret {NAMESPACE}/{SECRET}: created")
            return people
        if status != 409:
            raise Failure(f"the API server answered {status}, and Secret {NAMESPACE}/{SECRET} is not created")
        status, secret = api("GET", f"{path}/{SECRET}")
    if status != 200:
        raise Failure(f"the API server answered {status}, and Secret {NAMESPACE}/{SECRET} is not read")
    return stored(secret)


def main(admin, server, account):
    failed = 0
    try:
        kratos = caller(admin)
        for person in kept_people(kubernetes(server, account), kratos):
            try:
                hold(kratos, person)
            except Failure as failure:
                print(failure, file=sys.stderr)
                failed = 1
        return failed
    except Failure as failure:
        print(failure, file=sys.stderr)
    except Exception as error:  # noqa: BLE001
        print(f"the run stopped at {type(error).__name__}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
