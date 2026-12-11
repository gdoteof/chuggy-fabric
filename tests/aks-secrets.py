#!/usr/bin/env python3
"""Refuse an AKS cluster whose workloads read a Secret nothing writes, read off
`kubectl kustomize` output and never off the files.

    aks-secrets.py <repository root>

EVERY SECRET A WORKLOAD UNDER cluster/aks/ READS IS WRITTEN FROM THE KEY VAULT.
Each `secretName`, `secretKeyRef`, `secretRef` and projected `secret` in what
the layers render names a Secret, and each key it names, that a
ClusterExternalSecret or ExternalSecret of the `secrets` layer writes into that
namespace, or one of the tokens the minter's tokens.json, as the
`github-app-token-minter` layer renders it, mints into that namespace, which
the vault does not carry. A Secret written under another name, into another
namespace or without the key is a pod that never starts.

THE MAPPING IS THE ONE gtr's WORKLOADS READ. Every Secret it writes is read in
that namespace by something gtr's Flux or an AKS layer applies, and carries
every key gtr's read there: on AKS those directories are overlaid, not
rewritten. A GitHub App's key
lands in `chuggy` alone, and the admit App's in no Secret: no ExternalSecret
reads `chuggy-github-app-admit-private-key`, which only the minter reads, as
gtr's host copies the admit key into no Secret. Each Key Vault secret is named `<Secret>-<key>`, lower
case, `_` as `-`, which Key Vault accepts. `postgres-admin-password`,
Terraform's server administrator, lands in `ory`, where the Job that makes the
databases reads it, and `postgres-backup`, whose backup dumps every database,
and in no other. A key a template composes, as Ory's DSNs are, merges over the
mapped keys with engine v2 and names only them.

THE STORE SERVES THE MAPPING'S NAMESPACES AND NO OTHER, reading
`${KEY_VAULT_URI}` as the controller's workload identity, and every
ExternalSecret reads that store and owns its Secret. The controller runs as the
service account `external-secrets` in `external-secrets`, the subject Terraform
federated, annotated with `${EXTERNAL_SECRETS_CLIENT_ID}` and labelled for the
webhook to inject its token; and `secrets` waits on the layer that serves its
kinds.

THE README's TABLE IS THE MAPPING, row for row, under "Secrets from the Key
Vault".

WHAT THIS CANNOT SEE: that the vault holds each value, which an operator
loads; that a chart reads the Secret its values name, beyond Grafana's
`existingSecret`; and what AKS accepts, which is a server-side dry run.
"""

import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
AKS = ROOT / "cluster" / "aks"
STORE = "key-vault"
NAMESPACE_LABEL = "kubernetes.io/metadata.name"
ESO_GROUP = "external-secrets.io/"
# The directories gtr's Flux applies, a release's two read as the copy in git.
GTR = ["apps", "build-system", "chug-gy", "chuggy", "chuggy-migrate", "headlamp", "track-record"]
# The minter's list of what it mints, in the ConfigMap its layer renders.
MINTER = ("github-app-token-minter", "github-app-token-minter", "tokens.json")
APP_KEYS = {"chuggy-github-app-portal", "chuggy-github-app-worker", "chuggy-github-app-admit"}
# The admit App's key: the minter reads it, and nothing maps it.
UNMAPPED = "chuggy-github-app-admit-private-key"
# Terraform's Postgres administrator, into the namespaces whose Jobs read it:
# the one that makes the databases and roles, cluster/aks/ory/database.yaml,
# and the backup that dumps every database, cluster/aks/postgres-backup/.
CONFINED = {"postgres-admin-password": {"ory", "postgres-backup"}}
WHOLE = "*"

failures = []


def refuse(message):
    failures.append(message)


def kustomize(path):
    # As kustomize-controller builds: a layer may name a file anywhere in the
    # source, as cluster/aks/ory/ names gtr's under cluster/apps/.
    result = subprocess.run(
        ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(path)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        refuse(f"{path} does not render: {result.stderr.strip()}")
        return []
    return [document for document in yaml.safe_load_all(result.stdout) if document]


def reads(value, namespace, found):
    """Every Secret a document reads, by namespace and name, with the keys it
    names, or WHOLE for one it reads every key of."""
    if isinstance(value, dict):
        ref = value.get("secretKeyRef")
        if isinstance(ref, dict):
            found[(namespace, ref.get("name"))].add(ref.get("key"))
        ref = value.get("secretRef")
        if isinstance(ref, dict) and isinstance(ref.get("name"), str):
            found[(namespace, ref["name"])].add(WHOLE)
        if isinstance(value.get("secretName"), str):
            keys = [item.get("key") for item in value.get("items") or []]
            found[(namespace, value["secretName"])].update(keys or [WHOLE])
        projected = value.get("secret")
        if isinstance(projected, dict) and isinstance(projected.get("name"), str):
            keys = [item.get("key") for item in projected.get("items") or []]
            found[(namespace, projected["name"])].update(keys or [WHOLE])
        # A chart's own reference, as kube-prometheus-stack's Grafana takes its
        # admin credential: the Secret, and each key a sibling `...Key` names.
        if isinstance(value.get("existingSecret"), str):
            keys = [v for k, v in value.items() if k.endswith("Key") and isinstance(v, str)]
            found[(namespace, value["existingSecret"])].update(keys or [WHOLE])
        for key, item in value.items():
            if key != "metadata":
                reads(item, namespace, found)
    elif isinstance(value, list):
        for item in value:
            reads(item, namespace, found)


def read_by(documents):
    found = defaultdict(set)
    for document in documents:
        if str(document.get("apiVersion", "")).startswith(ESO_GROUP):
            continue
        metadata = document.get("metadata") or {}
        namespace = metadata.get("namespace")
        # A HelmRelease's workloads run in its target namespace.
        if document.get("kind") == "HelmRelease":
            namespace = (document.get("spec") or {}).get("targetNamespace") or namespace
        reads(document, namespace, found)
    return found


def vault_name(secret, key):
    return f"{secret}-{key}".lower().replace("_", "-")


# --- the layers -------------------------------------------------------------

layers = {}
for layer in kustomize(AKS / "flux"):
    if layer.get("kind") != "Kustomization":
        continue
    path = (layer.get("spec") or {}).get("path", "")
    if not path.startswith("./cluster/aks/"):
        refuse(f"layer {layer['metadata'].get('name')} applies {path}, not a directory under cluster/aks/")
        continue
    layers[layer["metadata"]["name"]] = (layer, kustomize(ROOT / path))

for required in ("external-secrets", "secrets"):
    if required not in layers:
        refuse(f"cluster/aks/flux declares no layer `{required}`")
if "secrets" in layers:
    depends = [d.get("name") for d in (layers["secrets"][0].get("spec") or {}).get("dependsOn") or []]
    if "external-secrets" not in depends:
        refuse("the `secrets` layer does not wait on `external-secrets`, whose release serves its kinds")

everything = [document for _, rendered in layers.values() for document in rendered]

# (namespace, Secret) the minter writes, with the key it writes.
MINTED = {}
minter, configmap, entry = MINTER
lists = [
    d["data"][entry]
    for d in (layers.get(minter) or (None, []))[1]
    if d.get("kind") == "ConfigMap" and d["metadata"].get("namespace") == configmap and entry in (d.get("data") or {})
]
if len(lists) != 1:
    refuse(f"the `{minter}` layer renders {len(lists)} ConfigMaps carrying {entry}, not one")
else:
    MINTED = {(t["namespace"], t["secretName"]): {"token"} for t in json.loads(lists[0])["tokens"].values()}


def of_kind(kind):
    return [d for d in everything if d.get("kind") == kind and str(d.get("apiVersion", "")).startswith(ESO_GROUP)]


# --- the controller ---------------------------------------------------------

releases = [
    d
    for d in everything
    if d.get("kind") == "HelmRelease" and ((d.get("spec") or {}).get("chart") or {}).get("spec", {}).get("chart") == "external-secrets"
]
if len(releases) != 1:
    refuse(f"the AKS layers release External Secrets Operator {len(releases)} times, not once")
else:
    spec = releases[0].get("spec") or {}
    values = spec.get("values") or {}
    account = values.get("serviceAccount") or {}
    if spec.get("targetNamespace") != "external-secrets" or account.get("name") != "external-secrets":
        refuse(
            "External Secrets Operator does not run as external-secrets/external-secrets, "
            "the only subject its identity is federated with"
        )
    if (account.get("annotations") or {}).get("azure.workload.identity/client-id") != "${EXTERNAL_SECRETS_CLIENT_ID}":
        refuse("the controller's service account does not name ${EXTERNAL_SECRETS_CLIENT_ID} as its identity")
    if (values.get("podLabels") or {}).get("azure.workload.identity/use") != "true":
        refuse("the controller's pod is not labelled for the workload identity webhook")
    if account.get("create") is False:
        refuse("the chart does not create the controller's service account")
    if spec.get("valuesFrom"):
        refuse("External Secrets Operator's release reads valuesFrom, which this check cannot hold")
    rbac = values.get("rbac") or {}
    for role in ("Edit", "Admin"):
        if rbac.get(f"aggregateTo{role}") is not False:
            refuse(
                f"the chart aggregates ExternalSecret creation into every namespace's `{role.lower()}` role: "
                "an ExternalSecret in one namespace reads what the mapping gives any other"
            )

WRITES = {"create", "update", "patch", "*"}
for document in everything:
    if document.get("kind") not in ("Role", "ClusterRole"):
        continue
    for rule in document.get("rules") or []:
        groups = set(rule.get("apiGroups") or [])
        if ("external-secrets.io" in groups or "*" in groups) and WRITES & set(rule.get("verbs") or []):
            refuse(
                f"{document['kind']} {document['metadata'].get('name')} lets its holders write "
                "external-secrets.io objects, and so read any secret the mapping names"
            )

# --- the store and the mapping ----------------------------------------------

stores = {d["metadata"]["name"]: d for d in of_kind("ClusterSecretStore")}
store = stores.get(STORE)
if set(stores) != {STORE}:
    refuse(f"the AKS layers declare the stores {sorted(stores)}, not `{STORE}` alone")
if of_kind("SecretStore"):
    refuse("the AKS layers declare a namespaced SecretStore")

# (namespace, Secret) -> {key: Key Vault secret}
written = defaultdict(dict)
# (Key Vault secret, Secret, key) -> namespaces, as the README's rows read
rows = defaultdict(set)


def mapping(where, spec, namespaces):
    store_ref = spec.get("secretStoreRef") or {}
    if store_ref != {"kind": "ClusterSecretStore", "name": STORE}:
        refuse(f"{where} reads {store_ref}, not ClusterSecretStore {STORE}")
    target = spec.get("target") or {}
    if target.get("creationPolicy", "Owner") != "Owner":
        refuse(f"{where} does not own its Secret, which deleting it then leaves behind")
    if spec.get("dataFrom"):
        refuse(f"{where} carries `dataFrom`, whose keys no render shows")
    secret = target.get("name")
    for entry in spec.get("data") or []:
        key = entry.get("secretKey")
        remote = (entry.get("remoteRef") or {}).get("key")
        if remote == UNMAPPED:
            refuse(f"{where} maps `{UNMAPPED}`, which only the token minter reads")
        if remote in CONFINED and not set(namespaces) <= CONFINED[remote]:
            refuse(f"{where} maps `{remote}` into {sorted(namespaces)}, not {sorted(CONFINED[remote])} alone")
        if remote != vault_name(secret, key) or not re.fullmatch(r"[0-9a-zA-Z-]{1,127}", remote or ""):
            refuse(f"{where} reads {secret}/{key} from `{remote}`, not `{vault_name(secret, key)}`")
        for namespace in namespaces:
            if key in written[(namespace, secret)]:
                refuse(f"{where} writes {namespace}/{secret}/{key}, which another mapping writes")
            written[(namespace, secret)][key] = remote
        rows[(remote, secret, key)].update(namespaces)
    # A key composed from the ones above, as Ory's DSNs are from a password:
    # merged over them, and naming only them.
    template = target.get("template") or {}
    if template:
        if (template.get("engineVersion"), template.get("mergePolicy")) != ("v2", "Merge"):
            refuse(f"{where}'s template does not merge over its data with engine v2")
        mapped = {entry.get("secretKey") for entry in spec.get("data") or []}
        for key, text in (template.get("data") or {}).items():
            for named in re.findall(r"\{\{[^}]*\}\}", text):
                index = re.fullmatch(r'\{\{ index \. "([^"]+)" \}\}', named)
                if not index or index.group(1) not in mapped:
                    refuse(f"{where} composes {secret}/{key} from `{named}`, not a key it maps")
            for namespace in namespaces:
                if key in written[(namespace, secret)]:
                    refuse(f"{where} writes {namespace}/{secret}/{key}, which another mapping writes")
                written[(namespace, secret)][key] = None
        extra = set(template) - {"engineVersion", "mergePolicy", "data"}
        if extra:
            refuse(f"{where}'s template carries {sorted(extra)}, whose keys no render shows")


for document in of_kind("ClusterExternalSecret"):
    spec = document.get("spec") or {}
    where = f"ClusterExternalSecret {document['metadata']['name']}"
    namespaces = []
    for selector in spec.get("namespaceSelectors") or []:
        labels = selector.get("matchLabels") or {}
        if set(selector) != {"matchLabels"} or set(labels) != {NAMESPACE_LABEL}:
            refuse(f"{where} selects namespaces by {selector}, not by name")
        else:
            namespaces.append(labels[NAMESPACE_LABEL])
    if spec.get("namespaceSelector") or spec.get("namespaces") or not namespaces:
        refuse(f"{where} does not name its namespaces in `namespaceSelectors` alone")
    if spec.get("externalSecretName") != document["metadata"]["name"]:
        refuse(f"{where} makes its ExternalSecret under another name")
    external = dict(spec.get("externalSecretSpec") or {})
    # An unnamed target is the ExternalSecret's name.
    external["target"] = {"name": spec.get("externalSecretName"), **(external.get("target") or {})}
    mapping(where, external, namespaces)

for document in of_kind("ExternalSecret"):
    metadata = document["metadata"]
    spec = dict(document.get("spec") or {})
    # An unnamed target is the ExternalSecret's name.
    spec["target"] = {"name": metadata["name"], **(spec.get("target") or {})}
    mapping(f"ExternalSecret {metadata.get('namespace')}/{metadata['name']}", spec, [metadata.get("namespace")])

if not written:
    refuse("the AKS layers write no Secret from the Key Vault")

if store:
    provider = ((store.get("spec") or {}).get("provider") or {}).get("azurekv") or {}
    if (provider.get("authType"), provider.get("vaultUrl")) != ("WorkloadIdentity", "${KEY_VAULT_URI}"):
        refuse(f"ClusterSecretStore {STORE} does not read ${{KEY_VAULT_URI}} as a workload identity")
    if provider.get("serviceAccountRef") or provider.get("authSecretRef"):
        refuse(f"ClusterSecretStore {STORE} signs in as something other than the controller's identity")
    conditions = (store.get("spec") or {}).get("conditions") or []
    served = {namespace for condition in conditions for namespace in condition.get("namespaces") or []}
    if (
        len(conditions) != 1
        or set(conditions[0]) != {"namespaces"}
        or served != {namespace for namespace, _ in written}
    ):
        refuse(
            f"ClusterSecretStore {STORE} serves {sorted(served) or 'every namespace'}, "
            f"not the namespaces the mapping writes into, {sorted({n for n, _ in written})}"
        )

for (namespace, secret) in written:
    if secret in APP_KEYS and namespace != "chuggy":
        refuse(f"{secret}, a GitHub App's private key, is written into {namespace}")
    if secret == "chuggy-github-app-admit":
        refuse(f"{secret}, the admit App's private key, is written into {namespace}, and only the minter reads it")
    if (namespace, secret) in MINTED:
        refuse(f"{namespace}/{secret} is written from the Key Vault, and the minter writes it")

# --- what the AKS layers' workloads read ------------------------------------

aks = read_by(everything)
for (namespace, secret), keys in sorted(aks.items(), key=str):
    if (namespace, secret) in MINTED:
        for key in sorted(keys - {WHOLE} - MINTED[(namespace, secret)]):
            refuse(f"a workload in {namespace} reads {secret}/{key}, and the minter writes `token` alone")
        continue
    if (namespace, secret) not in written:
        refuse(f"a workload in {namespace} reads the Secret {secret}, which no ExternalSecret writes there")
        continue
    for key in sorted(keys - {WHOLE}):
        if key not in written[(namespace, secret)]:
            refuse(f"a workload in {namespace} reads {secret}/{key}, which its ExternalSecret does not write")

# --- what gtr's workloads read ----------------------------------------------

gtr = read_by([document for directory in GTR for document in kustomize(ROOT / "cluster" / directory)])
for (namespace, secret), keys in sorted(written.items()):
    if (namespace, secret) not in gtr and (namespace, secret) not in aks:
        refuse(f"nothing gtr's Flux or an AKS layer applies reads the Secret {secret} in {namespace}, which the mapping writes")
        continue
    for key in sorted(gtr[(namespace, secret)] - {WHOLE}):
        if key not in keys:
            refuse(f"gtr's workloads read {namespace}/{secret}/{key}, which the mapping does not write")

# --- the README -------------------------------------------------------------

readme = (ROOT / "README.md").read_text()
section = re.search(r"^### Secrets from the Key Vault\n(.*?)(?=^#)", readme, re.M | re.S)
table = {}
if not section:
    refuse("README.md has no section `### Secrets from the Key Vault`")
else:
    for line in section.group(1).splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not line.startswith("| `") or len(cells) != 4:
            continue
        remote, namespaces, secret, key = (re.findall(r"`([^`]+)`", cell) for cell in cells)
        if len(remote) != 1 or len(secret) != 1 or len(key) != 1:
            refuse(f"README.md's row `{line}` is not one secret, its namespaces, a Secret and a key")
            continue
        row = (remote[0], secret[0], key[0])
        if row in table:
            refuse(f"README.md lists `{remote[0]}` twice")
        table[row] = set(namespaces)
if table != dict(rows):
    for row in sorted(set(table) | set(rows)):
        if table.get(row) != rows.get(row):
            refuse(f"README.md maps {row} into {sorted(table.get(row, []))}, the layer into {sorted(rows.get(row, []))}")

for failure in failures:
    print(failure, file=sys.stderr)
if failures:
    sys.exit(1)
print(f"AKS secrets: {len(written)} Secrets from {len(rows)} Key Vault secrets, held")
