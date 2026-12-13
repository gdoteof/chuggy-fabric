#!/usr/bin/env python3
"""Point the cutover's names at a tunnel, and redirect gtr's, through
Cloudflare's API (cutover/README.md, "Switch").

    cloudflare.py rehearse|switch|rollback --aks-tunnel <uuid> --gtr-tunnel <uuid> [--apply]

The token is read from CLOUDFLARE_API_TOKEN and never printed; it needs
Zone Read and DNS Write on chug.gy and vteng.io, and Dynamic URL Redirects
Write (Single Redirect rules) on vteng.io: the Key Vault's
`cloudflare-token-cutover` (infra/cloudflare). Each name is a proxied CNAME to `<uuid>.cfargotunnel.com`,
by the tunnel's UUID, which is what `cloudflared tunnel route dns` writes and
which this writes by API instead, so it can be read back, rolled back and
tested.

REHEARSE points every chug.gy name, the site's (`chug.gy` and `www`)
included, at AKS's tunnel, so the rehearsal verifies the site AKS will serve.
It leaves every vteng.io name where it is and writes no redirect.

SWITCH points every chug.gy name, the site's included, at AKS's tunnel; each
vteng.io name hosts.SERVED at AKS's tunnel too, which serves it under its
chug.gy name; and adds a Single Redirect rule for each vteng.io name
hosts.REDIRECTED: 308 to its chug.gy name, path and query kept. The
redirected names' records are left on gtr's tunnel, so the rule has a proxied
name to answer on and removing it is the whole of undoing it, but for a name
hosts.SERVED_PATHS names. That one's record goes to AKS's tunnel, whose
routes serve those paths under its chug.gy name, and its rule excepts them:

    (http.host eq "auth.vteng.io" and not http.request.uri.path in {"/oauth2/token"})

`not` binds tighter than `and` in Cloudflare's Rules language, and applies to
the comparison after it; a set's members are separated by spaces.

ROLLBACK undoes the switch: the site's names and hosts.SERVED back to gtr's
tunnel, the other chug.gy names deleted, and the redirect rules removed. A
name in hosts.REDIRECTED goes back to gtr's tunnel where it is on AKS's,
whether or not hosts.SERVED_PATHS still names it, so a rollback after a
served path has gone from hosts.py still returns its name; one that is not on
AKS's tunnel is left as it is, unread for refusal.

A name the mode changes holding an A or AAAA record, or a CNAME to anything
but one of the two tunnels, is refused before anything is changed. Without --apply this
prints each change and makes none; with it, it writes the redirect rules
first, the change Cloudflare is likeliest to refuse, so that a refusal leaves
every name as it was; then each name, and reads every name back.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hosts  # noqa: E402

API = "https://api.cloudflare.com/client/v4"
PHASE = "http_request_dynamic_redirect"
REF = "chuggy-cutover-"
# A write that failed may have left some names changed: every run reads each
# name and the rules afresh and makes only what differs.
RERUN = "; whether it applied is unknown, and what came before it stands: run again, which makes what is left"


class Cloudflare:
    def __init__(self, base, token):
        self.base, self.token = base.rstrip("/"), token

    def call(self, method, path, body=None):
        request = urllib.request.Request(
            self.base + path, method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read())["result"]
        except urllib.error.HTTPError as error:
            if error.code == 404 and method == "GET":
                return None
            sys.exit(f"cloudflare.py: {method} {path}: {error.code} {error.read().decode()[:500]}"
                     + RERUN * (method != "GET"))
        except (urllib.error.URLError, OSError) as error:
            sys.exit(f"cloudflare.py: {method} {path}: no answer ({error})" + RERUN * (method != "GET"))

    def zone(self, name):
        found = self.call("GET", f"/zones?name={urllib.parse.quote(name)}")
        if not found:
            sys.exit(f"cloudflare.py: the token reaches no zone {name}")
        return found[0]["id"]

    def records(self, zone, name):
        return self.call("GET", f"/zones/{zone}/dns_records?name={urllib.parse.quote(name)}&per_page=100") or []


def zone_of(name):
    return "chug.gy" if name == "chug.gy" or name.endswith(".chug.gy") else "vteng.io"


def target(uuid):
    return f"{uuid}.cfargotunnel.com"


def desired(mode, aks, gtr):
    """{name: tunnel target or None to delete}, and whether the redirects are wanted.

    Rollback returns each redirected name to gtr's tunnel only where it is on
    AKS's (main() skips the rest unread for refusal): the switch moves those
    with served paths, and one whose served path has since been removed from
    hosts.py keeps its record on AKS's tunnel."""
    chug = [n for n in hosts.CHUG_GY if n not in hosts.SITE]
    if mode == "rehearse":
        return {n: aks for n in hosts.CHUG_GY}, None
    if mode == "switch":
        served = hosts.SERVED + sorted(hosts.SERVED_PATHS)
        return {**{n: aks for n in hosts.CHUG_GY}, **{n: aks for n in served}}, True
    return {**{n: None for n in chug}, **{n: gtr for n in hosts.SITE + hosts.SERVED + hosts.REDIRECTED}}, False


def redirect_expression(old):
    """The requests to OLD its rule redirects: all of them, but the paths AKS serves."""
    paths = hosts.SERVED_PATHS.get(old)
    if not paths:
        return f'(http.host eq "{old}")'
    if any('"' in p or "\\" in p for p in paths):
        sys.exit(f"cloudflare.py: a path of {old} needs quoting: {paths}")
    served = " ".join('"' + p + '"' for p in paths)
    return f'(http.host eq "{old}" and not http.request.uri.path in {{{served}}})'


def redirect_summary(old):
    paths = hosts.SERVED_PATHS.get(old)
    return f"{old} -> {hosts.MOVED[old]}" + (f" but {' '.join(paths)}" if paths else "")


def redirect_rule(old):
    new = hosts.MOVED[old]
    paths = hosts.SERVED_PATHS.get(old)
    return {
        "ref": REF + old.split(".")[0],
        "description": f"cutover: {old} to {new}, path and query kept"
                       + (f"; {', '.join(paths)} served by AKS" if paths else ""),
        "expression": redirect_expression(old),
        "action": "redirect",
        "action_parameters": {"from_value": {
            "status_code": 308,
            "target_url": {"expression": f'concat("https://{new}", http.request.uri.path)'},
            "preserve_query_string": True,
        }},
        "enabled": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("mode", choices=["rehearse", "switch", "rollback"])
    parser.add_argument("--aks-tunnel", required=True)
    parser.add_argument("--gtr-tunnel", required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--api", default=API, help=argparse.SUPPRESS)
    args = parser.parse_args()
    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not token:
        sys.exit("cloudflare.py: CLOUDFLARE_API_TOKEN is not set")
    aks, gtr = target(args.aks_tunnel), target(args.gtr_tunnel)
    if aks == gtr:
        sys.exit("cloudflare.py: the two tunnels are one")
    cf = Cloudflare(args.api, token)
    zones = {z: cf.zone(z) for z in ("chug.gy", "vteng.io")}
    names, redirects = desired(args.mode, aks, gtr)

    changes, refused = [], []
    for name, want in sorted(names.items()):
        zone = zones[zone_of(name)]
        found = cf.records(zone, name)
        if (args.mode == "rollback" and name in hosts.REDIRECTED and name not in hosts.SERVED
                and not any(r["type"] == "CNAME" and r["content"] == aks for r in found)):
            names.pop(name)
            continue
        others = [r for r in found if r["type"] in ("A", "AAAA")
                  or (r["type"] == "CNAME" and r["content"] not in (aks, gtr))]
        if others:
            refused.append(f"{name} holds {', '.join(r['type'] + ' ' + r['content'] for r in others)}")
            continue
        cname = next((r for r in found if r["type"] == "CNAME"), None)
        if want is None:
            if cname:
                changes.append(("delete", name, zone, cname, None))
        elif cname is None:
            changes.append(("create", name, zone, None, want))
        elif cname["content"] != want or not cname.get("proxied"):
            changes.append(("update", name, zone, cname, want))

    entry = cf.call("GET", f"/zones/{zones['vteng.io']}/rulesets/phases/{PHASE}/entrypoint")
    rules = (entry or {}).get("rules") or []
    kept = [r for r in rules if not str(r.get("ref", "")).startswith(REF)]
    ours = [redirect_rule(n) for n in hosts.REDIRECTED] if redirects else []
    current = [r for r in rules if str(r.get("ref", "")).startswith(REF)]
    rules_change = redirects is not None and [
        {k: r.get(k) for k in ("ref", "expression", "action_parameters")} for r in current
    ] != [{k: r.get(k) for k in ("ref", "expression", "action_parameters")} for r in ours]

    if refused:
        for line in refused:
            print(f"refused: {line}", file=sys.stderr)
        sys.exit(1)
    for verb, name, _, record, want in changes:
        was = f" (was {record['content']})" if record else ""
        print(f"{verb} {name}" + (f" CNAME {want} proxied" if want else "") + was)
    if rules_change:
        print(f"redirect rules in vteng.io's {PHASE}: {len(current)} -> {len(ours)}"
              f" ({', '.join(redirect_summary(n) for n in hosts.REDIRECTED) if ours else 'removed'});"
              f" {len(kept)} other rules kept")
    if not changes and not rules_change:
        print(f"# {args.mode}: every name already as it should be")
        return
    if not args.apply:
        print("# dry run: --apply makes these changes")
        return

    if rules_change:
        cf.call("PUT", f"/zones/{zones['vteng.io']}/rulesets/phases/{PHASE}/entrypoint", {"rules": kept + ours})
        print("+ redirect rules written")
    for verb, name, zone, record, want in changes:
        body = {"type": "CNAME", "name": name, "content": want, "proxied": True, "ttl": 1,
                "comment": "chuggy cutover"}
        if verb == "create":
            cf.call("POST", f"/zones/{zone}/dns_records", body)
        elif verb == "update":
            cf.call("PUT", f"/zones/{zone}/dns_records/{record['id']}", body)
        else:
            cf.call("DELETE", f"/zones/{zone}/dns_records/{record['id']}")
        print(f"+ {verb} {name}")

    wrong = []
    for name, want in names.items():
        cnames = [r["content"] for r in cf.records(zones[zone_of(name)], name) if r["type"] == "CNAME"]
        if cnames != ([want] if want else []):
            wrong.append(f"{name}: {cnames}")
    if wrong:
        sys.exit(f"cloudflare.py: not as written: {'; '.join(wrong)}")
    print(f"# {args.mode}: every name reads back as written")


if __name__ == "__main__":
    main()
