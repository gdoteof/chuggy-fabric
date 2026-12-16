#!/usr/bin/env python3
"""Refuse an AKS render in which Keto's server does not name its pool, or
anything else does, read off `kubectl kustomize` output and never off the files.

    aks-keto-pool.py <repository root>

ONLY A DSN IS RESOLVED, AS THE KUBELET AND EXTERNAL SECRETS RESOLVE IT: each
`DSN` a container is given, and each variable its `$(VAR)` expands from. A
`secretKeyRef` is the template the `ory` ExternalSecret writes that key from,
in the render of cluster/aks/secrets, and a `$(VAR)` is expanded from the
variables named before it in the same container, `$$(` escaping one. A key
the ExternalSecret fetches from the vault as it is has no value the render
shows, so a DSN that is one, or expands from one, is refused rather than
read; so is a reference left unexpanded, because the server would be handed
it as written. No other variable is resolved: of its `secretKeyRef` this
holds only that a ClusterExternalSecret selecting `ory` writes the key.

So, in the render of cluster/aks/ory:

- Keto's server gets a DSN whose query is `sslmode=require` and
  `max_conns=10&max_idle_conns=10`;
- Keto's `migrate` init container, and every container of Hydra and Kratos,
  gets a DSN naming no pool option;
- and the `keto` Secret's `dsn` names none either: Keto reads DSN once, at
  start, and a change to a Secret rolls no pod, so an option there reaches a
  pod only when it next restarts.

WHAT THIS CANNOT SEE: that keto v26.2.0 reads these options from the query,
which is ory/x's `sqlcon.ParseConnectionOptions`; `${POSTGRES_HOST}`, which
Flux substitutes and which no query is in.
"""

import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import yaml

ROOT = Path(sys.argv[1]).resolve()
ORY = "ory"
POOL = {"max_conns": ["10"], "max_idle_conns": ["10"]}
TLS = {"sslmode": ["require"]}
# What ory/x's sqlcon reads to size a pool.
POOL_OPTIONS = {"max_conns", "max_idle_conns", "max_conn_lifetime", "max_conn_idle_time"}
REFERENCE = re.compile(r"\$\$|\$\(([A-Za-z_][A-Za-z0-9_.-]*)\)")

failures = []


def refuse(message):
    failures.append(message)


def render(directory):
    result = subprocess.run(
        # As kustomize-controller builds: cluster/aks/ory/ names gtr's files
        # under cluster/apps/.
        ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(ROOT / directory)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit(f"aks-keto-pool: {directory} does not render: {result.stderr.strip()}")
    return [document for document in yaml.safe_load_all(result.stdout) if document]


ory = render("cluster/aks/ory")
secrets = render("cluster/aks/secrets")

# Each key a ClusterExternalSecret selecting `ory` writes, by (Secret, key):
# its template's value, or FETCHED for a key written as the vault holds it.
# A template drops the fetched keys unless its mergePolicy is Merge.
FETCHED = None
writes = {}
for document in secrets:
    if document.get("kind") != "ClusterExternalSecret":
        continue
    names = [
        selector.get("matchLabels", {}).get("kubernetes.io/metadata.name")
        for selector in document["spec"].get("namespaceSelectors") or []
    ]
    if ORY not in names:
        continue
    spec = document["spec"]["externalSecretSpec"]
    target = spec["target"]["name"]
    template = spec["target"].get("template")
    if template is None or template.get("mergePolicy") == "Merge":
        for entry in spec.get("data") or []:
            writes[(target, entry["secretKey"])] = FETCHED
    for key, value in ((template or {}).get("data") or {}).items():
        writes[(target, key)] = value


def deployments():
    return [d for d in ory if d.get("kind") == "Deployment" and d["metadata"].get("namespace") == ORY]


def containers(found):
    spec = found["spec"]["template"]["spec"]
    return spec.get("initContainers", []) + spec.get("containers", [])


for found in deployments():
    for container in containers(found):
        for entry in container.get("env") or []:
            reference = (entry.get("valueFrom") or {}).get("secretKeyRef")
            if reference and (reference["name"], reference["key"]) not in writes:
                refuse(
                    f"{found['metadata']['name']}'s {container['name']} reads {entry['name']} from "
                    f"{reference['name']}/{reference['key']}, which no ClusterExternalSecret selecting "
                    f"{ORY} writes"
                )


class Unread(Exception):
    """A value this cannot read, whose refusal is already made."""


def resolve(where, container, name, before=None):
    """The value `name` has in a container, from the variables before index
    `before`, or all of them; None where none of them is `name`."""
    env = (container.get("env") or [])[:before]
    index = next((i for i in reversed(range(len(env))) if env[i]["name"] == name), None)
    if index is None:
        return None
    entry = env[index]
    if "value" in entry:
        def expand(match):
            if match.group(0) == "$$":
                return "$"
            value = resolve(where, container, match.group(1), index)
            if value is None:
                refuse(
                    f"{where}'s {entry['name']} names $({match.group(1)}), which no "
                    "variable before it defines, so it is passed as written"
                )
                return match.group(0)
            return value

        return REFERENCE.sub(expand, entry["value"])
    reference = (entry.get("valueFrom") or {}).get("secretKeyRef")
    if reference is None:
        refuse(f"{where}'s {name} is neither a value nor a secretKeyRef, which this cannot read")
        raise Unread
    key = (reference["name"], reference["key"])
    if key not in writes:
        raise Unread  # refused with every other reference
    if writes[key] is FETCHED:
        refuse(
            f"{where}'s {name} is {key[0]}/{key[1]}, which its ExternalSecret fetches as it is, "
            "so the render shows no value of it to read"
        )
        raise Unread
    return writes[key]


def query(dsn):
    return parse_qs(urlsplit(dsn).query, keep_blank_values=True, strict_parsing=True)


def deployment(name):
    found = [d for d in deployments() if d["metadata"]["name"] == name]
    if len(found) != 1:
        raise SystemExit(f"aks-keto-pool: the ory layer renders {len(found)} Deployment {ORY}/{name}")
    return {c["name"]: c for c in containers(found[0])}


def dsn_query(where, container):
    """The query of the DSN a container is given; None where it is not read."""
    try:
        value = resolve(where, container, "DSN")
    except Unread:
        return None
    if value is None:
        raise SystemExit(f"aks-keto-pool: {where} is given no DSN")
    return query(value)


keto = deployment("keto")
for wanted in ("keto", "migrate"):
    if wanted not in keto:
        raise SystemExit(f"aks-keto-pool: Deployment {ORY}/keto has no container {wanted}")

server = dsn_query("keto's server", keto["keto"])
if server is not None:
    for option, value in {**TLS, **POOL}.items():
        if server.get(option) != value:
            refuse(f"keto's server DSN gives {option}={server.get(option)}, not {value}")
    extra = POOL_OPTIONS & set(server) - set(POOL)
    if extra:
        refuse(f"keto's server DSN also names {sorted(extra)}")

unpooled = [("keto's migrate", keto["migrate"])] + [
    (f"{name}'s {container}", entry)
    for name in ("hydra", "kratos")
    for container, entry in deployment(name).items()
    if "DSN" in {e["name"] for e in entry.get("env") or []}
]
for where, container in unpooled:
    named = POOL_OPTIONS & set(dsn_query(where, container) or {})
    if named:
        refuse(f"{where} DSN names {sorted(named)}, which this change gives keto's server alone")

stored = writes.get(("keto", "dsn"))
stored = POOL_OPTIONS & set(query(stored)) if stored is not FETCHED else set()
if stored:
    refuse(
        f"the keto Secret's dsn names {sorted(stored)}: a Secret change rolls no pod, so a pod keeps "
        "the DSN it started with"
    )

if failures:
    for failure in failures:
        print(f"aks-keto-pool: {failure}", file=sys.stderr)
    raise SystemExit(1)
