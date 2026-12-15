#!/usr/bin/env python3
"""Refuse an AKS render in which Keto's server does not name its pool, or
anything else does, read off `kubectl kustomize` output and never off the files.

    aks-keto-pool.py <repository root>

THE DSN A CONTAINER GETS IS RESOLVED AS THE KUBELET AND EXTERNAL SECRETS
RESOLVE IT: a `secretKeyRef` is the template the `ory` ExternalSecret writes
that key from, in the render of cluster/aks/secrets, and a `$(VAR)` is
expanded from the variables named before it in the same container, `$$(`
escaping one. A reference left unexpanded is refused, because the server
would be handed it as written.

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

# The keys each Secret in `ory` is written with, as the ExternalSecret's
# template writes them.
templates = {}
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
    templates[spec["target"]["name"]] = (spec["target"].get("template") or {}).get("data") or {}


def secret_value(reference):
    data = templates.get(reference["name"]) or {}
    if reference["key"] not in data:
        raise SystemExit(
            f"aks-keto-pool: no ExternalSecret in {ORY} templates {reference['name']}/{reference['key']}"
        )
    return data[reference["key"]]


def environment(container):
    """Each variable a container is given, resolved in order."""
    resolved = {}
    for entry in container.get("env") or []:
        if "value" in entry:
            def expand(match):
                if match.group(0) == "$$":
                    return "$"
                if match.group(1) not in resolved:
                    refuse(
                        f"{container['name']}'s {entry['name']} names $({match.group(1)}), which no "
                        "variable before it defines, so it is passed as written"
                    )
                    return match.group(0)
                return resolved[match.group(1)]

            resolved[entry["name"]] = REFERENCE.sub(expand, entry["value"])
        elif "secretKeyRef" in (entry.get("valueFrom") or {}):
            resolved[entry["name"]] = secret_value(entry["valueFrom"]["secretKeyRef"])
    return resolved


def query(dsn):
    return parse_qs(urlsplit(dsn).query, keep_blank_values=True, strict_parsing=True)


def deployment(name):
    found = [
        d
        for d in ory
        if d.get("kind") == "Deployment"
        and d["metadata"]["name"] == name
        and d["metadata"].get("namespace") == ORY
    ]
    if len(found) != 1:
        raise SystemExit(f"aks-keto-pool: the ory layer renders {len(found)} Deployment {ORY}/{name}")
    spec = found[0]["spec"]["template"]["spec"]
    return {c["name"]: c for c in spec.get("initContainers", []) + spec.get("containers", [])}


def dsn(where, container):
    value = environment(container).get("DSN")
    if value is None:
        raise SystemExit(f"aks-keto-pool: {where} is given no DSN")
    return value


keto = deployment("keto")
for wanted in ("keto", "migrate"):
    if wanted not in keto:
        raise SystemExit(f"aks-keto-pool: Deployment {ORY}/keto has no container {wanted}")

server = query(dsn("keto's server", keto["keto"]))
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
    named = POOL_OPTIONS & set(query(dsn(where, container)))
    if named:
        refuse(f"{where} DSN names {sorted(named)}, which this change gives keto's server alone")

stored = POOL_OPTIONS & set(query(secret_value({"name": "keto", "key": "dsn"})))
if stored:
    refuse(
        f"the keto Secret's dsn names {sorted(stored)}: a Secret change rolls no pod, so a pod keeps "
        "the DSN it started with"
    )

if failures:
    for failure in failures:
        print(f"aks-keto-pool: {failure}", file=sys.stderr)
    raise SystemExit(1)
