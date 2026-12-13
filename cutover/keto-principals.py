#!/usr/bin/env python3
"""Move every principal in Keto's relation tuples from gtr's issuer to AKS's
(cutover/README.md, "Data: principals"), through Keto's own APIs.

    keto-principals.py --read <keto read URL> --write <keto write URL> [--apply]

Run against AKS's Keto once gtr's database is restored into it and Ory is
resumed, with both ports forwarded:

    kubectl --context <aks> -n ory port-forward --address 127.0.0.1 svc/keto-read 4466:4466 &
    kubectl --context <aks> -n ory port-forward --address 127.0.0.1 svc/keto-write 4467:4467 &
    cutover/keto-principals.py --read http://127.0.0.1:4466 --write http://127.0.0.1:4467

chuggy and the site write a member into Keto as their principal,
`<length of issuer>:<issuer><subject>` (principals.sql's header), as a
tuple's subject. Keto stores each string as a UUID derived from it
(`uuid.NewV5(network, string)`, keto's uuid_mapping.go), so rewriting its
tables by SQL would mean deriving Keto's UUIDs outside Keto. Instead every
tuple is read through the read API, and each one with a string that begins
with the old issuer's principal is deleted and inserted again with that
string beginning with the new issuer's. That covers its object, its subject
and its subject set's object. All of it goes in one PATCH, which Keto applies
in one transaction.

It refuses, before changing anything, a string that names the old issuer's
principal other than at its start, and tuples naming both issuers'
principals at once. Where only the new issuer's are found, it says they are
already moved and changes nothing. Without --apply it prints each change and
makes none. With it, every tuple is read again afterwards: none names the old
issuer's principal, each moved tuple is there, and the count is the same.
"""
import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

OLD_ISSUER = "https://auth.vteng.io"
NEW_ISSUER = "https://auth.chug.gy"


def principal_prefix(issuer):
    return f"{len(issuer)}:{issuer}"


def request(method, url, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as response:
        payload = response.read()
        return json.loads(payload) if payload else None


def tuples(read):
    """Every relation tuple, following `next_page_token`."""
    found, token = [], ""
    while True:
        query = {"page_size": "500"}
        if token:
            query["page_token"] = token
        page = request("GET", f"{read}/relation-tuples?{urllib.parse.urlencode(query)}") or {}
        found.extend(page.get("relation_tuples") or [])
        token = page.get("next_page_token") or ""
        if not token:
            return found


def strings(t):
    """The tuple's strings that can name a principal, by where they sit."""
    yield "object", t.get("object")
    yield "subject_id", t.get("subject_id")
    subject_set = t.get("subject_set") or {}
    yield "subject_set.object", subject_set.get("object")


def moved(t, old_p, new_p):
    """The tuple with every string that begins with old_p beginning with new_p."""
    out = json.loads(json.dumps(t))

    def move(value):
        return new_p + value[len(old_p):] if isinstance(value, str) and value.startswith(old_p) else value

    out["object"] = move(out.get("object"))
    if "subject_id" in out:
        out["subject_id"] = move(out["subject_id"])
    if out.get("subject_set"):
        out["subject_set"]["object"] = move(out["subject_set"].get("object"))
    return out


def key(t):
    subject_set = t.get("subject_set") or {}
    return (t.get("namespace"), t.get("object"), t.get("relation"), t.get("subject_id"),
            subject_set.get("namespace"), subject_set.get("object"), subject_set.get("relation"))


def describe(t):
    subject = t.get("subject_id")
    if subject is None:
        s = t.get("subject_set") or {}
        subject = f"{s.get('namespace')}:{s.get('object')}#{s.get('relation')}"
    return f"{t.get('namespace')}:{t.get('object')}#{t.get('relation')}@{subject}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--read", required=True, help="Keto's read API, e.g. http://127.0.0.1:4466")
    parser.add_argument("--write", required=True, help="Keto's write API, e.g. http://127.0.0.1:4467")
    parser.add_argument("--old-issuer", default=OLD_ISSUER)
    parser.add_argument("--new-issuer", default=NEW_ISSUER)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    read, write = args.read.rstrip("/"), args.write.rstrip("/")
    old_p, new_p = principal_prefix(args.old_issuer), principal_prefix(args.new_issuer)

    def refuse(message):
        print(f"keto-principals: {message}", file=sys.stderr)
        sys.exit(1)

    before = tuples(read)
    changes, new_named = [], 0
    for t in before:
        for where, value in strings(t):
            if not isinstance(value, str):
                continue
            if old_p in value and not (value.startswith(old_p) and old_p not in value[len(old_p):]):
                refuse(f"{describe(t)}: its {where} names the old issuer's principal other than as itself")
            if new_p in value:
                new_named += 1
        after = moved(t, old_p, new_p)
        if key(after) != key(t):
            changes.append((t, after))

    print(f"# {len(before)} tuples, {len(changes)} name the old issuer's principal ({old_p} -> {new_p})")
    if not changes:
        if new_named:
            print(f"# none names the old issuer's principal, and {new_named} strings the new's: already moved")
            return
        refuse("no tuple names either issuer's principal: is this the restored Keto?")
    if new_named:
        refuse(f"{new_named} strings already name the new issuer's principal, beside the old's: "
               "something wrote under the new issuer first")
    existing = {key(t) for t in before}
    for old, new in changes:
        if key(new) in existing:
            refuse(f"{describe(new)} is already there, beside {describe(old)}")
        print(f"  {describe(old)}\n    -> {describe(new)}")

    if not args.apply:
        print("# dry run: --apply moves them, in one transaction")
        return

    patch = [{"action": "delete", "relation_tuple": old} for old, _ in changes]
    patch += [{"action": "insert", "relation_tuple": new} for _, new in changes]
    try:
        request("PATCH", f"{write}/admin/relation-tuples", patch)
    except urllib.error.HTTPError as error:
        refuse(f"Keto refused the patch, and applied none of it: {error.code} {error.read().decode(errors='replace')[:400]}")
    except (urllib.error.URLError, OSError) as error:
        refuse(f"the patch got no answer ({error}); Keto applies it whole or not at all, so run again, "
               "which reads every tuple afresh and moves what is left")
    print("# Keto applied the patch, in one transaction; reading every tuple back")

    after = tuples(read)
    keys = {key(t) for t in after}
    left = [t for t in after if any(isinstance(v, str) and old_p in v for _, v in strings(t))]
    if left:
        refuse(f"the patch was applied, yet {len(left)} tuples still name the old issuer's principal, "
               f"e.g. {describe(left[0])}: a delete matched no tuple. Each must be moved by hand "
               "(a run now refuses both issuers at once)")
    missing = [new for _, new in changes if key(new) not in keys]
    if missing:
        refuse(f"{len(missing)} moved tuples are not there, e.g. {describe(missing[0])}")
    if len(after) != len(before):
        refuse(f"Keto holds {len(after)} tuples, not the {len(before)} it held")
    print(f"# every principal moved: {len(changes)} tuples, {len(after)} in all, none names {old_p}")


if __name__ == "__main__":
    main()
