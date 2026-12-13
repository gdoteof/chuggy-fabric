#!/usr/bin/env python3
"""Move the OAuth2 clients Hydra stores from gtr's vteng.io hosts to their
chug.gy hosts, through Hydra's admin API (cutover/README.md, "Data: Ory's
domain").

    hydra-clients.py --admin <hydra admin URL> [--drop-former-audiences] [--apply]

Run against AKS's Hydra once gtr's database is restored into it, with the
admin port forwarded:

    kubectl --context <aks> -n ory port-forward --address 127.0.0.1 svc/hydra-admin 4445:4445
    cutover/hydra-clients.py --admin http://127.0.0.1:4445

Every field of every client is read. A URL in a top-level string or list of
strings -- redirect_uris, post_logout_redirect_uris, audience,
allowed_cors_origins, the *_uri fields -- whose host is one of gtr's that
hosts.py maps is rewritten to the chug.gy host, scheme, port, path and query
kept. A vteng.io host hosts.py does not map, or one anywhere else in a client
(its metadata, its JWKS), is refused before any client is changed, since it
cannot be moved by a rule.

BUT A MACHINE'S AUDIENCE KEEPS ITS FORMER VALUE BESIDE THE NEW ONE, for the
cutover's temporary bridge (cutover/README.md, "Switch", step 5). A machine is
a client whose `grant_types` is exactly `["client_credentials"]`, which is
how chuggy mints each runner's, chat host's and pool's (kasofsk/chuggy,
src/adapters/hydra/oauthClients.ts). Its `audience` becomes the moved list
followed by each value it moved, the new first, none twice:
`["https://chuggy.vteng.io/api"]` becomes `["https://app.chug.gy/api",
"https://chuggy.vteng.io/api"]`. A runner or chat host registered on gtr goes
on asking for the old audience, and AKS's pool plane accepts it
(CHUG_POOL_PLANE_OIDC_FORMER_AUDIENCES). Every other client is moved whole.

--drop-former-audiences ends the bridge: the same move, keeping no former
value, so each machine's audience is its chug.gy values alone.

Without --apply this prints each change and makes none. With it, each client
is read again just before it is changed, and refused if any field it changes
holds other than what was read, rather than overwritten; then it is changed by
one JSON Patch of `replace` operations. Hydra's patch takes no `test`
operation (it answers 500, "unsupported operation: test"), so the read stands
in for one; during the freeze nothing else writes a client between the two. A
patch does not touch the client's secret. Every client is then read again and
must name none of gtr's hosts, but for a machine's former audience beside its
new one, and with --drop-former-audiences not that either.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hosts import MOVED  # noqa: E402


def request(method, url, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as response:
        payload = response.read()
        return (json.loads(payload) if payload else None), response.headers


def clients(admin):
    """Every client, following Hydra's `Link: <...>; rel="next"` pages."""
    url = f"{admin}/admin/clients?page_size=200"
    found = []
    while url:
        page, headers = request("GET", url)
        found.extend(page or [])
        url = None
        for part in (headers.get("Link") or "").split(","):
            if 'rel="next"' in part:
                target = part[part.index("<") + 1:part.index(">")]
                url = urllib.parse.urljoin(admin + "/", target)
        if url and not page:
            break
    return found


def moved(value):
    """The URL with gtr's host replaced, or None if it names none of gtr's."""
    try:
        parts = urllib.parse.urlsplit(value)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if host not in MOVED:
        return None
    netloc = MOVED[host] + (f":{parts.port}" if parts.port else "")
    if "@" in parts.netloc:
        netloc = parts.netloc.rsplit("@", 1)[0] + "@" + netloc
    return urllib.parse.urlunsplit(parts._replace(netloc=netloc))


def names_vteng(value):
    return "vteng.io" in json.dumps(value).lower()


def machine(client):
    """A client that authenticates as itself alone, as chuggy mints a
    runner's, a chat host's and a pool's."""
    return client.get("grant_types") == ["client_credentials"]


def keeps_former(client, field, keep):
    return keep and field == "audience" and machine(client)


def once(values):
    return list(dict.fromkeys(values))


def plan(client, keep=True):
    """[(field, old, new)] for one client, and what cannot be moved. With
    KEEP, a machine's audience keeps each value it moves beside the new one."""
    changes, stuck = [], []
    for field, value in client.items():
        if field == "client_secret":
            continue
        if isinstance(value, str):
            new = moved(value)
            if new:
                changes.append((field, value, new))
            elif names_vteng(value):
                stuck.append(f"{field}: {value}")
        elif isinstance(value, list) and all(isinstance(v, str) for v in value):
            each = [moved(v) or v for v in value]
            stuck.extend(f"{field}: {v}" for v, n in zip(value, each) if v == n and names_vteng(v))
            new = each
            if field == "audience" and machine(client):
                new = once(each + ([v for v in value if moved(v)] if keep else []))
            if new != value:
                changes.append((field, value, new))
        elif names_vteng(value):
            stuck.append(f"{field}: {json.dumps(value)}")
    return changes, stuck


def lingering(client, keep=True):
    """Each value still naming one of gtr's hosts that the move does not keep:
    with KEEP, a machine's former audience is kept only beside its new one."""
    found = []
    for field, value in client.items():
        if field == "client_secret":
            continue
        values = [value] if isinstance(value, str) else value if isinstance(value, list) else []
        for v in values:
            new = isinstance(v, str) and moved(v)
            if new and not (keeps_former(client, field, keep) and new in values):
                found.append(f"{field}: {v}")
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--admin", required=True, help="Hydra's admin URL")
    parser.add_argument("--drop-former-audiences", action="store_true",
                        help="keep no machine's former audience: the bridge is over")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    admin = args.admin.rstrip("/")
    keep = not args.drop_former_audiences

    every = clients(admin)
    plans, refused = [], []
    for client in every:
        changes, stuck = plan(client, keep)
        refused.extend(f"{client['client_id']} {s}" for s in stuck)
        if changes:
            plans.append((client["client_id"], changes))
    print(f"# {len(every)} clients, {len(plans)} name gtr's hosts")
    for client_id, changes in plans:
        for field, old, new in changes:
            print(f"{client_id} {field}: {json.dumps(old)} -> {json.dumps(new)}")
    if refused:
        for line in refused:
            print(f"refused, a vteng.io host hosts.py does not move: {line}", file=sys.stderr)
        sys.exit(1)
    if not args.apply:
        print("# dry run: --apply patches each client")
        return
    for client_id, changes in plans:
        url = f"{admin}/admin/clients/{urllib.parse.quote(client_id, safe='')}"
        try:
            now, _ = request("GET", url)
        except (urllib.error.URLError, OSError) as error:
            sys.exit(f"hydra-clients: {client_id} could not be read again before its patch: {error}")
        if not isinstance(now, dict) or now.get("client_id") != client_id:
            sys.exit(f"hydra-clients: {client_id} refused: reading it again answered no such client")
        moved_since = [field for field, old, _ in changes if now.get(field) != old]
        if moved_since:
            sys.exit(f"hydra-clients: {client_id} refused: {' '.join(moved_since)} changed since it was read")
        patch = [{"op": "replace", "path": f"/{field}", "value": new} for field, _, new in changes]
        try:
            request("PATCH", url, patch)
        except urllib.error.HTTPError as error:
            sys.exit(f"hydra-clients: {client_id} refused the patch ({error.code}): {error.read().decode()}")
        except (urllib.error.URLError, OSError) as error:
            sys.exit(f"hydra-clients: {client_id}'s patch got no answer ({error}); whether it applied is unknown: "
                     "run again, which reads every client afresh")
        print(f"+ patched {client_id}")
    after = clients(admin)
    left = [c["client_id"] for c in after if plan(c, keep)[0] or lingering(c, keep)]
    if left:
        sys.exit(f"hydra-clients: still naming gtr's hosts: {' '.join(left)}")
    former = [c["client_id"] for c in after if any(moved(v) for v in c.get("audience") or [] if isinstance(v, str))]
    if former:
        print(f"# every client names chug.gy hosts; {len(former)} machines keep their former audience beside it,"
              " until --drop-former-audiences")
    else:
        print("# every client names chug.gy hosts" + ("" if keep else ", and no machine its former audience"))
        if keep:
            machines = sum(1 for c in after if machine(c))
            print(f"hydra-clients: warning: none of the {machines} machine clients keeps a former audience, so no"
                  " runner or chat host registered on gtr will be issued a token", file=sys.stderr)


if __name__ == "__main__":
    main()
