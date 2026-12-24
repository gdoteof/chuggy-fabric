#!/usr/bin/env python3
"""Refuse an AKS cluster whose workloads read a Secret nothing writes, read off
`kubectl kustomize` output and never off the files.

    aks-secrets.py <repository root>

EVERY SECRET A WORKLOAD UNDER cluster/aks/ READS IS WRITTEN FROM THE KEY VAULT.
Each `secretName`, `secretKeyRef`, `secretRef` and projected `secret` in what
the layers render names a Secret, and each key it names, that a
ClusterExternalSecret or ExternalSecret of the `secrets` layer writes into that
namespace, or one of the tokens the minter's tokens.json, as the
`github-app-token-minter` layer renders it, mints into that namespace, or the
one in MADE, which a job in the cluster makes; the vault carries neither. A
Secret written under another name, into another namespace or without the key is
a pod that never starts.

THE MAPPING IS THE ONE gtr's WORKLOADS READ. Every Secret it writes is read in
that namespace by something gtr's Flux or an AKS layer applies, the
scheduler's credential mounts among them, read in the namespace it places
pods in, and carries
every key gtr's read there: on AKS those directories are overlaid, not
rewritten. A Secret in AHEAD is mapped before what reads it, and refused
once something does. A GitHub App's key
lands in `chuggy` alone, and the admit App's in no Secret: no ExternalSecret
reads `chuggy-github-app-admit-private-key`, which only the minter reads, as
gtr's host copies the admit key into no Secret. Each Key Vault secret is named `<Secret>-<key>`, lower
case, `_` as `-`, which Key Vault accepts. `postgres-admin-password`,
Terraform's server administrator, lands in `postgres-setup`, where the Jobs
that make databases read it, and in no other; `postgres-backup-password`, the
role the backup dumps as, in `postgres-backup` and `postgres-setup`, and in no
other; `chuggy-hosting-source-identity` and `identity-source-identity`, the
deploy keys builds fetch chuggy-ai/chuggy-hosting and chuggy-ai/identity
with, in `chuggy-build`, and in no other; and
`chug-source-identity`, the one the orchestrator's own build fetches
chuggy-ai/chuggy with, in `chug-build`, and in no other; and
`chug-server-config`, the orchestrator's configuration, in `chug`, and in no
other; and `chug-alert-discord`, the webhook the orchestrator's alerts are sent
to, in `monitoring`, and in no other; and the Hosting API's
`chuggy-hosting-api-cloudflare-api-token` and
`chuggy-hosting-api-operator-token` in `chuggy-hosting`, and in no other, and
its `chuggy-hosting-api-password` there and in `postgres-setup`, where the Job
that gives it to the role reads it, and in no other; and the identity
service's `identity-owner-password` and `identity-app-password` in `identity`
and in `postgres-setup`, and in no other; and the mail relay's
`kratos-courier-smtp-token` in `ory`, for Kratos's courier, and in `identity`,
and in no other; and the door's `door-keys-jwks` in
`door` and, through a template that writes its public members alone, in
`ory`, and in no other. A key a template composes, as Ory's DSNs are, merges over the mapped
keys with engine v2 and names only them, but for the orchestrator's two
configurations, which DERIVED holds whole. A template that replaces them
instead, as the door's public set's does, writes its own keys alone: what it
maps is read under a name the vault holds for another Secret's key, and is
written nowhere, and the README's row is the key the template writes.

THE STORE SERVES THE MAPPING'S NAMESPACES AND NO OTHER, reading
`${KEY_VAULT_URI}` as the controller's workload identity, and every
ExternalSecret reads that store and owns its Secret. The controller runs as the
service account `external-secrets` in `external-secrets`, the subject Terraform
federated, annotated with `${EXTERNAL_SECRETS_CLIENT_ID}` and labelled for the
webhook to inject its token; and `secrets` waits on the layer that serves its
kinds.

THE README's TABLE IS THE MAPPING, row for row, under "Secrets from the Key
Vault".

WHAT READS THEM IS NARROWED, AND NOTHING HERE WIDENS IT AGAIN. Every RBAC
object a layer renders is read as tests/aks-secret-readers.py reads a cluster,
and a reader of Secrets it makes is one cluster/aks/secret-readers.json
allows. A chart's own RBAC is not rendered here, so its release's values are
read instead, for each setting that would widen it: Traefik reading
Secrets in namespaces other than those its RoleBindings grant, or all of
them, which are those whose Ingresses it serves; kube-state-metrics'
`secrets` collector; Grafana's and Loki's RBAC cluster-wide, or a sidecar
searching beyond `monitoring`; the Prometheus operator's instances beyond
`monitoring`; Alloy reading Secrets at all; and the post-render patch that
takes Secrets out of Traefik's, the operator's and the External Secrets
certificate controller's ClusterRoles, missing or no longer guarded by its
`test`.

WHAT THIS CANNOT SEE: that the vault holds each value, which an operator
loads; that a chart reads the Secret its values name, beyond Grafana's
`existingSecret`; what a chart's RBAC is at its pinned version, and so whether
a post-render patch's `test` still holds, which the release learns when Flux
renders it; and what AKS accepts, which is a server-side dry run. Who reads
Secrets on the live cluster is tests/aks-secret-readers.py's, run against it.
"""

import importlib.util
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
# Terraform's Postgres administrator, into the one namespace whose Jobs read
# it, where every Job that makes a database runs, cluster/aks/postgres-setup/;
# and the role the backup dumps as, there, where a Job makes it, and where the
# backup reads it, cluster/aks/postgres-backup/; and the deploy keys on
# chuggy-ai/chuggy-hosting, chuggy-ai/identity and chuggy-ai/chuggy, the
# orchestrator's, each into the one namespace whose build fetches it,
# `chuggy-build` for the first two and the orchestrator's own `chug-build`; the orchestrator's configuration, into
# the one namespace whose server mounts it; the webhook its alerts are sent to,
# into the one namespace whose Alertmanager posts to it; and the orchestrator's
# database password, into the one namespace whose Job gives it to the role:
# the server reads it from the vault itself; and the Hosting API's
# Cloudflare key and operator token, into its namespace alone, and its
# database password, there and into the one namespace whose Job gives it to
# the role; and the identity service's two database passwords likewise;
# and the mail relay's token, into the two namespaces whose pods send mail;
# and the door's signing keys, into its namespace, and into `ory` only as the
# input of the template that keeps their public members (tests/aks-door.py
# runs it).
CONFINED = {
    "postgres-admin-password": {"postgres-setup"},
    "postgres-backup-password": {"postgres-setup", "postgres-backup"},
    "chuggy-hosting-source-identity": {"chuggy-build"},
    "identity-source-identity": {"chuggy-build"},
    "chug-database-password": {"postgres-setup"},
    "chug-source-identity": {"chug-build"},
    "chug-server-config": {"chug"},
    "chug-alert-discord": {"monitoring"},
    "chuggy-hosting-api-cloudflare-api-token": {"chuggy-hosting"},
    "chuggy-hosting-api-operator-token": {"chuggy-hosting"},
    "chuggy-hosting-api-password": {"chuggy-hosting", "postgres-setup"},
    "identity-owner-password": {"identity", "postgres-setup"},
    "identity-app-password": {"identity", "postgres-setup"},
    "kratos-courier-smtp-token": {"ory", "identity"},
    "door-keys-jwks": {"door", "ory"},
}
# Mapped before anything mounts it, because a pod naming a Secret that is not
# there does not start: a Secret a layer is about to read is listed here until
# it does, and refused here once something reads it.
AHEAD = set()
# A key a template makes of a mapped key's JSON and not of its text, by Secret
# and key: these templates and no other. tests/aks-chug.py runs them.
DERIVED = {
    ("chug-server", "api.json"): '{{ set (index . "config" | mustFromJson) "effects" false | toJson }}',
    ("chug-server", "effects.json"): '{{ omit (index . "config" | mustFromJson) "effects" | toJson }}',
}
# Made in the cluster by a job, by namespace and Secret, with the key it writes:
# the orchestrator's for the identity service's events, which
# cluster/aks/ory/chug-events-key.py makes and tests/aks-hydra-events-client.py
# holds to this name and key.
MADE = {("chug", "chug-events-key"): {"key.json"}}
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
        # An AlertmanagerConfig's receiver, whose address is a Secret's key.
        ref = value.get("apiURL")
        if isinstance(ref, dict):
            found[(namespace, ref.get("name"))].add(ref.get("key"))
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


# The scheduler mounts each Secret this names into the pods it places, in the
# namespace the other names: a read as a volume's `secretName` is, written in
# a string.
MOUNTS = "CHUG_SCHEDULER_WORKER_CREDENTIAL_MOUNTS"
PLACED_IN = "CHUG_SCHEDULER_CLUSTER_NAMESPACE"


def placed(document, found):
    """Every Secret a container's MOUNTS names, by the namespace its PLACED_IN
    names, with the key it mounts."""
    pod = (((document.get("spec") or {}).get("template") or {}).get("spec")) or {}
    for container in pod.get("containers") or []:
        env = {e.get("name"): e.get("value") for e in container.get("env") or []}
        if MOUNTS not in env:
            continue
        if not env.get(PLACED_IN):
            refuse(f"{document['metadata'].get('name')} mounts credentials into pods and names no {PLACED_IN}")
            continue
        for mount in json.loads(env[MOUNTS]).values():
            found[(env[PLACED_IN], mount.get("secretName"))].add(mount.get("key") or WHOLE)


def read_by(documents):
    found = defaultdict(set)
    for document in documents:
        if str(document.get("apiVersion", "")).startswith(ESO_GROUP):
            continue
        # A kind's schema describes `secretName` and `secretKeyRef`, and reads
        # nothing.
        if document.get("kind") == "CustomResourceDefinition":
            continue
        metadata = document.get("metadata") or {}
        namespace = metadata.get("namespace")
        # A HelmRelease's workloads run in its target namespace.
        if document.get("kind") == "HelmRelease":
            namespace = (document.get("spec") or {}).get("targetNamespace") or namespace
        reads(document, namespace, found)
        placed(document, found)
    return found


def vault_name(secret, key):
    return f"{secret}-{key}".lower().replace("_", "-")


# --- the layers -------------------------------------------------------------

# `chuggy` and `chuggy-migrate` read chuggy's release, and the orchestrator's
# three layers its own, rendered as
# tests/aks-release-layer.py builds one; every other layer a directory under
# cluster/aks/.
_spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")
release_layer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_layer)

layers = {}
for layer in kustomize(AKS / "flux"):
    if layer.get("kind") != "Kustomization":
        continue
    spec = layer.get("spec") or {}
    path = spec.get("path", "")
    if spec.get("sourceRef") not in (release_layer.RELEASE, release_layer.CHUG_RELEASE) and not path.startswith("./cluster/aks/"):
        refuse(f"layer {layer['metadata'].get('name')} applies {path}, not a directory under cluster/aks/")
        continue
    try:
        layers[layer["metadata"]["name"]] = (layer, release_layer.render(ROOT, layer))
    except release_layer.Unrenderable as error:
        refuse(str(error))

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
# (where, Key Vault secret) a replacing template reads and writes nowhere,
# and every Key Vault secret a mapping writes under the vault's name for it
replaced_inputs = []
named_in_vault = set()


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
    template = target.get("template") or {}
    replaces = bool(template) and template.get("mergePolicy") == "Replace"
    for entry in spec.get("data") or []:
        key = entry.get("secretKey")
        remote = (entry.get("remoteRef") or {}).get("key")
        if remote == UNMAPPED:
            refuse(f"{where} maps `{UNMAPPED}`, which only the token minter reads")
        if remote in CONFINED and not set(namespaces) <= CONFINED[remote]:
            refuse(f"{where} maps `{remote}` into {sorted(namespaces)}, not {sorted(CONFINED[remote])} alone")
        if replaces:
            # Read by the template and written nowhere: the vault's name for
            # it is another mapping's, held once every mapping is read.
            replaced_inputs.append((where, remote))
            continue
        if remote != vault_name(secret, key) or not re.fullmatch(r"[0-9a-zA-Z-]{1,127}", remote or ""):
            refuse(f"{where} reads {secret}/{key} from `{remote}`, not `{vault_name(secret, key)}`")
        named_in_vault.add(remote)
        for namespace in namespaces:
            if key in written[(namespace, secret)]:
                refuse(f"{where} writes {namespace}/{secret}/{key}, which another mapping writes")
            written[(namespace, secret)][key] = remote
        rows[(remote, secret, key)].update(namespaces)
    # A key composed from the ones above, as Ory's DSNs are from a password:
    # merged over them, and naming only them. Or a Secret the template
    # writes whole, replacing them: its keys alone are written, each a row,
    # and what it reads of them is by `index . "<key>"` alone.
    if replaces:
        if template.get("engineVersion") != "v2":
            refuse(f"{where}'s template does not write with engine v2")
        mapped = {entry.get("secretKey") for entry in spec.get("data") or []}
        remotes = {(entry.get("remoteRef") or {}).get("key") for entry in spec.get("data") or []}
        for key, text in (template.get("data") or {}).items():
            named = re.findall(r'index \. "([^"]+)"', text)
            if not named or not set(named) <= mapped or re.search(r'(?<![\w$)])\.[A-Za-z]', text.replace('index . "', "")):
                refuse(f"{where} writes {secret}/{key} from {sorted(set(named))}, not by index of the keys it maps alone")
            for namespace in namespaces:
                if key in written[(namespace, secret)]:
                    refuse(f"{where} writes {namespace}/{secret}/{key}, which another mapping writes")
                written[(namespace, secret)][key] = None
            for remote in remotes:
                rows[(remote, secret, key)].update(namespaces)
    elif template:
        if (template.get("engineVersion"), template.get("mergePolicy")) != ("v2", "Merge"):
            refuse(f"{where}'s template does not merge over its data with engine v2")
        mapped = {entry.get("secretKey") for entry in spec.get("data") or []}
        for key, text in (template.get("data") or {}).items():
            for named in [] if DERIVED.get((secret, key)) == text else re.findall(r"\{\{[^}]*\}\}", text):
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
for where, remote in replaced_inputs:
    if remote not in named_in_vault:
        refuse(f"{where} reads `{remote}`, which no mapping writes under the vault's name for it")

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
    if (namespace, secret) in MADE:
        refuse(f"{namespace}/{secret} is written from the Key Vault, and a job in the cluster makes it")

# --- what the AKS layers' workloads read ------------------------------------

aks = read_by(everything)
# A Tekton Task names a Secret by its run's parameter, as
# `chuggy-runner-release-token-$(params.package)`: it reads each Secret the
# name can be in its namespace, and is refused if that is none.
for (namespace, secret), keys in sorted(aks.items(), key=str):
    if "$(params." not in secret:
        continue
    del aks[(namespace, secret)]
    pattern = re.compile("".join(
        "[a-z0-9-]+" if part.startswith("$(params.") else re.escape(part)
        for part in re.split(r"(\$\(params\.[a-z0-9-]+\))", secret)
    ) + "$")
    named = [s for n, s in list(MINTED) + list(written) if n == namespace and pattern.match(s)]
    if not named:
        refuse(f"a workload in {namespace} reads a Secret named {secret}, and nothing writes one there")
    for name in named:
        aks[(namespace, name)] |= keys
for (namespace, secret), keys in sorted(aks.items(), key=str):
    if (namespace, secret) in MINTED:
        for key in sorted(keys - {WHOLE} - MINTED[(namespace, secret)]):
            refuse(f"a workload in {namespace} reads {secret}/{key}, and the minter writes `token` alone")
        continue
    if (namespace, secret) in MADE:
        for key in sorted(keys - {WHOLE} - MADE[(namespace, secret)]):
            refuse(f"a workload in {namespace} reads {secret}/{key}, which the job that makes it does not write")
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
    if (namespace, secret) in AHEAD:
        if (namespace, secret) in gtr or (namespace, secret) in aks:
            refuse(f"{namespace}/{secret} is read now, and AHEAD still lists it as mapped before its reader")
        continue
    if (namespace, secret) not in gtr and (namespace, secret) not in aks:
        refuse(f"nothing gtr's Flux or an AKS layer applies reads the Secret {secret} in {namespace}, which the mapping writes")
        continue
    for key in sorted(gtr[(namespace, secret)] - {WHOLE}):
        if key not in keys:
            refuse(f"gtr's workloads read {namespace}/{secret}/{key}, which the mapping does not write")

# --- who reads them ----------------------------------------------------------

spec_ = importlib.util.spec_from_file_location("secret_readers", ROOT / "tests" / "aks-secret-readers.py")
secret_readers = importlib.util.module_from_spec(spec_)
spec_.loader.exec_module(secret_readers)
allowlist = json.loads((AKS / "secret-readers.json").read_text())
permitted = {entry["subject"]: set(entry["namespaces"]) for entry in allowlist["readers"]}

rbac = [d for d in everything if d.get("kind") in ("ClusterRole", "Role", "ClusterRoleBinding", "RoleBinding")]
for subject, namespaces in sorted(secret_readers.readers(rbac).items()):
    for namespace in sorted(namespaces):
        if not ({secret_readers.EVERYWHERE, namespace} & permitted.get(subject, set())):
            refuse(f"the AKS layers let {subject} read Secrets in {namespace}, which cluster/aks/secret-readers.json does not allow")

# A reader AKS creates and binds is allowed for AKS's binding alone: a layer
# that created its ServiceAccount, bound it, ran a pod as it, asked for its
# token, or named it in a chart's values in its namespace, would be given that
# binding's reach, which neither check above sees as new. A chart's render is
# not seen here, so its values are searched for the account's name.
aks_own = {entry["subject"] for entry in allowlist["readers"] if entry.get("installedBy") == "AKS"}


def service_account_names(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in ("serviceAccountName", "serviceAccount") and isinstance(inner, str):
                yield inner
            yield from service_account_names(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from service_account_names(inner)


def strings(value):
    if isinstance(value, dict):
        for inner in value.values():
            yield from strings(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from strings(inner)
    elif isinstance(value, str):
        yield value


for document in everything:
    kind, metadata = document.get("kind"), document.get("metadata") or {}
    namespace = metadata.get("namespace")
    if kind == "HelmRelease":
        spec = document.get("spec") or {}
        target = spec.get("targetNamespace") or namespace
        for name in set(strings(spec.get("values") or {})):
            if f"ServiceAccount:{target}/{name}" in aks_own:
                refuse(f"the HelmRelease {metadata.get('name')}'s values name {name} in {target}, whose Secret access AKS grants (cluster/aks/secret-readers.json)")
        continue
    for name in set(service_account_names(document.get("spec") or {})):
        if f"ServiceAccount:{namespace}/{name}" in aks_own:
            refuse(f"the {kind} {metadata.get('name')} runs as ServiceAccount:{namespace}/{name}, whose Secret access AKS grants (cluster/aks/secret-readers.json)")
    if kind == "Secret":
        owner = (metadata.get("annotations") or {}).get("kubernetes.io/service-account.name")
        if owner and f"ServiceAccount:{namespace}/{owner}" in aks_own:
            refuse(f"the Secret {metadata.get('name')} asks for ServiceAccount:{namespace}/{owner}'s token, whose Secret access AKS grants (cluster/aks/secret-readers.json)")
    if kind == "ServiceAccount":
        key = f"ServiceAccount:{metadata.get('namespace')}/{metadata.get('name')}"
        if key in aks_own:
            refuse(f"an AKS layer creates {key}, whose Secret access AKS grants (cluster/aks/secret-readers.json)")
    elif kind in ("RoleBinding", "ClusterRoleBinding"):
        for subject in document.get("subjects") or []:
            key = secret_readers.subject_key(subject, metadata.get("namespace"))
            if key in aks_own:
                refuse(f"the {kind} {metadata.get('name')} binds {key}, whose Secret access AKS grants (cluster/aks/secret-readers.json)")


def release(chart):
    found = [d for d in everything if d.get("kind") == "HelmRelease" and ((d.get("spec") or {}).get("chart") or {}).get("spec", {}).get("chart") == chart]
    if len(found) != 1:
        refuse(f"the AKS layers release {chart} {len(found)} times, not once")
        return {}, {}
    return found[0].get("spec") or {}, (found[0].get("spec") or {}).get("values") or {}


def at(values, *path):
    for key in path:
        values = values.get(key) if isinstance(values, dict) else None
    return values


def strips(spec, chart, cluster_role):
    """Whether the release's post-render patch takes every read of Secrets
    out of the ClusterRole, behind a `test` that the rule is the one meant."""
    for renderer in spec.get("postRenderers") or []:
        for patch in (renderer.get("kustomize") or {}).get("patches") or []:
            target = patch.get("target") or {}
            if (target.get("kind"), target.get("name")) != ("ClusterRole", cluster_role):
                continue
            ops = yaml.safe_load(patch.get("patch") or "") or []
            for test, change in zip(ops, ops[1:]):
                if test.get("op") != "test" or not secret_readers.reading([test.get("value") or {}]):
                    continue
                path = test.get("path")
                if change == {"op": "remove", "path": path}:
                    return
                rule = dict(test["value"], resources=change.get("value"))
                if change.get("op") == "replace" and change.get("path") == f"{path}/resources" and not secret_readers.reading([rule]):
                    return
    refuse(f"{chart}'s release does not patch Secrets out of the ClusterRole {cluster_role}, behind a `test` of the rule")


# Traefik: the namespaces each provider watches are those it is bound to read
# Secrets in, which are those whose Ingresses it routes.
spec, values = release("traefik")
providers = [at(values, "providers", p, "namespaces") for p in ("kubernetesIngress", "kubernetesCRD")]
watched = set(providers[0] or [])
if not all(providers) or set(providers[1]) != watched:
    refuse(f"Traefik's providers watch {providers}, not one list of namespaces each: an empty one is every namespace")
if spec:
    strips(spec, "traefik", "traefik-kube-system")
TRAEFIK = {"kind": "ServiceAccount", "name": "traefik", "namespace": "kube-system"}
granted = set()
for binding in rbac:
    if (binding.get("roleRef") or {}).get("name") != "traefik-reads-secrets":
        continue
    if binding.get("kind") != "RoleBinding" or binding.get("subjects") != [TRAEFIK]:
        refuse(f"{binding.get('kind')} {binding['metadata']['name']} binds traefik-reads-secrets other than as a RoleBinding of Traefik alone")
        continue
    granted.add(binding["metadata"].get("namespace"))
served = {d["metadata"].get("namespace") for d in everything if d.get("kind") in ("Ingress", "IngressRoute")}
for document in everything:
    if document.get("kind") != "HelmRelease":
        continue
    stack = [(document.get("spec") or {}).get("values") or {}]
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            ingress = value.get("ingress")
            if isinstance(ingress, dict) and ingress.get("enabled") is True:
                served.add(document["spec"].get("targetNamespace") or document["metadata"].get("namespace"))
            stack.extend(value.values())
        elif isinstance(value, list):
            stack.extend(value)
if not (watched == granted == served):
    refuse(
        f"Traefik watches {sorted(watched)}, reads Secrets in {sorted(granted)} and routes Ingresses in "
        f"{sorted(served)}: one namespace list, or it routes nothing until it can read them"
    )

# kube-prometheus-stack: kube-state-metrics, Grafana and the operator.
spec, values = release("kube-prometheus-stack")
collectors = at(values, "kube-state-metrics", "collectors")
if not isinstance(collectors, list) or "secrets" in collectors or "secrets" in (at(values, "kube-state-metrics", "collectorsExtra") or []):
    refuse("kube-state-metrics' collectors are not a list without `secrets`; the chart's default lists every Secret")
if secret_readers.reading(at(values, "kube-state-metrics", "rbac", "extraRules")):
    refuse("kube-state-metrics' extra rules read Secrets")
if at(values, "grafana", "rbac", "namespaced") is not True or at(values, "grafana", "rbac", "extraClusterRoleRules") or at(values, "grafana", "rbac", "namespaces"):
    refuse("Grafana's RBAC is not a Role in `monitoring` alone")
if at(values, "grafana", "sidecar", "dashboards", "searchNamespace") != "monitoring":
    refuse("Grafana's dashboards sidecar does not search `monitoring` alone; the chart's default is every namespace")
for name, sidecar in (at(values, "grafana", "sidecar") or {}).items():
    if isinstance(sidecar, dict) and sidecar.get("searchNamespace") not in (None, "monitoring"):
        refuse(f"Grafana's {name} sidecar searches {sidecar['searchNamespace']}, not `monitoring`")
for key in ("prometheusInstanceNamespaces", "alertmanagerInstanceNamespaces", "alertmanagerConfigNamespaces", "thanosRulerInstanceNamespaces"):
    if at(values, "prometheusOperator", key) != ["monitoring"]:
        refuse(f"the Prometheus operator's {key} is not [monitoring]; unset, it watches Secrets in every namespace")
if spec:
    strips(spec, "kube-prometheus-stack", "kube-prometheus-stack-operator")

# Loki's rules sidecar.
spec, values = release("loki")
if at(values, "rbac", "namespaced") is not True or at(values, "sidecar", "rules", "searchNamespace") not in (None, "monitoring"):
    refuse("Loki's RBAC is not a Role in `monitoring`, or its rules sidecar searches beyond it")

# Alloy.
spec, values = release("alloy")
if not at(values, "rbac", "rules") or secret_readers.reading(at(values, "rbac", "rules")) or secret_readers.reading(at(values, "rbac", "clusterRules")):
    refuse("Alloy's rules are the chart's default, or read Secrets; its configuration reads none")

# External Secrets' certificate controller.
spec, values = release("external-secrets")
if spec:
    strips(spec, "external-secrets", "external-secrets-cert-controller")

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
