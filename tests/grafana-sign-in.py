#!/usr/bin/env python3
"""Refuse a Grafana that would let in a person who is not the company's own.

Every chuggy member can reach Grafana's sign-in, and a person Grafana lets in
reads every series in Prometheus and every pod's log line in Loki, whatever
tenant. Settings of the release's `grafana.ini` decide who that is, and each
reads correctly beside the others. What this holds, of the values the release
in the rendered `apps` layer hands the chart:

- A SIGN-IN ADMITS THE COMPANY'S OWN PEOPLE BY ID, AND NO ONE ELSE.
  `auth.generic_oauth.groups_attribute_path` is the one expression
  contains(`[<ids>]`, sub) && `["<group>"]` || `[]`
  and `allowed_groups` is that group alone. The ids are, as a set, the Kratos
  identity ids Headlamp's `chuggy-company-view` names in the rendered
  `headlamp` layer, so the two admit the same people; tests/headlamp.py holds
  that binding to Users `chuggy:<Kratos identity id>`. Grafana reads the
  expression over the person's ID token and userinfo, whose `sub` Hydra writes,
  at every sign-in, and refuses a person it gives no group, whether or not it
  holds an account for them. The expression is also evaluated here: each id
  gets the group, and another id, or none, gets nothing. Sign-up at a sign-in
  is not held, since it makes an account only for a person already admitted.
- NONE IS MADE AT THE FORM, AND NONE IS NEEDED: `users.allow_sign_up` and
  `auth.anonymous.enabled` are false.
- NONE IS FOUND BY AN ADDRESS: `auth.oauth_allow_insecure_email_lookup` is
  false. The address in a chuggy ID token is only the person's word, so a
  lookup by it signs a member in as whoever holds the address they give.
- NOTHING ELSE SETS THEM. A variable `GF_<SECTION>_<KEY>` sets a setting over
  `grafana.ini`, so none of the five is named in `env`, `envValueFrom` or
  `envRenderSecret`. `envFromSecret`, `envFromSecrets` and `envFromConfigMaps`
  give Grafana every key of what they name, and the release's `valuesFrom`
  and `postRenderers` change what the chart is handed or renders, so none of
  those is set.

Each false is said, and said `false`: one left out is Grafana's default, and
Grafana's default for each is not false.

WHAT THIS CANNOT SEE: the chart's render, AKS's release, which
tests/aks-entry-point.py holds to this one by HELD, and a Generic OAuth
configuration saved in Grafana's own Administration > Authentication page,
which Grafana stores in its database and puts over `grafana.ini`.
"""

import json
import re
import sys
from pathlib import Path

import jmespath
import yaml

NAMESPACE = "monitoring"
RELEASE = "kube-prometheus-stack"
BINDING = "chuggy-company-view"
USER_PREFIX = "chuggy:"
OAUTH = "auth.generic_oauth"
# Each section and key of grafana.ini that makes, needs or finds an account,
# each held false.
FALSE = (
    ("users", "allow_sign_up"),
    ("auth.anonymous", "enabled"),
    ("auth", "oauth_allow_insecure_email_lookup"),
)
# The two that decide whom a sign-in admits.
GATE = ((OAUTH, "groups_attribute_path"), (OAUTH, "allowed_groups"))
# Every setting this holds, which an overlay of this release may not change.
HELD = FALSE + GATE
EXPRESSION = re.compile(
    r"contains\(`(?P<ids>\[[^`]*\])`, sub\) && `\[\"(?P<group>[^\"]+)\"\]` \|\| `\[\]`"
)
# A Kratos identity id that no person holds.
STRANGER = "00000000-0000-0000-0000-000000000000"
# The chart's arms that give Grafana a variable by name.
NAMED = ("env", "envValueFrom", "envRenderSecret")
# The chart's arms that give Grafana every key of a Secret or ConfigMap.
WHOLE = ("envFromSecret", "envFromSecrets", "envFromConfigMaps")
# What changes the values a HelmRelease hands its chart, or what it renders.
UNREAD = ("valuesFrom", "postRenderers")


def refuse(message):
    raise SystemExit(f"grafana-sign-in: {message}")


def variables(section, key):
    """The variables Grafana reads a setting from over grafana.ini, by value and by file."""
    name = "GF_" + f"{section}_{key}".upper().replace(".", "_").replace("-", "_")
    return (name, f"{name}__FILE")


def documents(path):
    return [document for document in yaml.safe_load_all(Path(path).read_text()) if document]


def one(rendered, kind, name, namespace=None):
    found = [
        document
        for document in rendered
        if document.get("kind") == kind
        and document["metadata"]["name"] == name
        and document["metadata"].get("namespace") == namespace
    ]
    if len(found) != 1:
        where = f"{namespace}/{name}" if namespace else name
        refuse(f"expected one {kind} {where}, found {len(found)}")
    return found[0]


def company(binding):
    """The Kratos identity ids the binding names, each a User under USER_PREFIX."""
    ids = []
    for subject in binding.get("subjects") or []:
        name = subject.get("name") or ""
        if subject.get("kind") != "User" or not name.startswith(USER_PREFIX):
            refuse(f"{BINDING} names {subject.get('kind')} {name!r}, not a User {USER_PREFIX}<Kratos identity id>")
        ids.append(name[len(USER_PREFIX):])
    if not ids:
        refuse(f"{BINDING} names no one")
    return ids


def admits(ini, people):
    """Refuse a gate that admits other than PEOPLE, or that does not evaluate as it reads."""
    oauth = ini.get(OAUTH) or {}
    expression = oauth.get("groups_attribute_path")
    match = EXPRESSION.fullmatch(expression) if isinstance(expression, str) else None
    if not match:
        refuse(f"grafana.ini [{OAUTH}] groups_attribute_path is {expression!r}, not {EXPRESSION.pattern}")
    listed = json.loads(match["ids"])
    if not all(isinstance(person, str) for person in listed) or len(set(listed)) != len(listed):
        refuse(f"grafana.ini [{OAUTH}] groups_attribute_path lists {listed!r}, not distinct ids")
    if set(listed) != set(people):
        refuse(f"grafana.ini [{OAUTH}] groups_attribute_path admits {sorted(listed)}, where {BINDING} names {sorted(people)}")
    group = match["group"]
    if oauth.get("allowed_groups") != group:
        refuse(f"grafana.ini [{OAUTH}] allowed_groups is {oauth.get('allowed_groups')!r}, not {group!r} alone")
    for person in people:
        if jmespath.search(expression, {"sub": person}) != [group]:
            refuse(f"groups_attribute_path does not give {person} the group {group!r}")
    for token in ({"sub": STRANGER}, {}):
        if jmespath.search(expression, token) != []:
            refuse(f"groups_attribute_path gives {token} a group")


def main():
    if len(sys.argv) != 3:
        refuse("usage: grafana-sign-in.py RENDERED_APPS RENDERED_HEADLAMP")
    spec = one(documents(sys.argv[1]), "HelmRelease", RELEASE, NAMESPACE)["spec"]
    people = company(one(documents(sys.argv[2]), "ClusterRoleBinding", BINDING))
    for field in UNREAD:
        if spec.get(field):
            refuse(f"the release carries {field}, which can set Grafana's sign-in where this does not read")
    grafana = (spec.get("values") or {}).get("grafana") or {}
    ini = grafana.get("grafana.ini") or {}
    for section, key in FALSE:
        value = (ini.get(section) or {}).get(key)
        if value is not False:
            refuse(f"grafana.ini [{section}] {key} is {value!r}, not false")
    admits(ini, people)
    for arm in WHOLE:
        if grafana.get(arm):
            refuse(f"grafana.{arm} gives Grafana every key of what it names, which can set its sign-in where this does not read")
    named = {name for arm in NAMED for name in grafana.get(arm) or {}}
    for section, key in HELD:
        for name in variables(section, key):
            if name in named:
                refuse(f"Grafana's environment sets {name}, which is grafana.ini [{section}] {key}")


if __name__ == "__main__":
    main()
