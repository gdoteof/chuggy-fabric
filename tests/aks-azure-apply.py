#!/usr/bin/env python3
"""Refuse an `azure-apply` layer that gives a run of infra/azure more than it
stands in, read off `kubectl kustomize` output and never off the files.

    aks-azure-apply.py <repository root>

THE LAYER IS ITS OWN. cluster/aks/flux declares `azure-apply`, reading
`fabric` at ./cluster/aks/azure-apply, waiting on no other layer, and
substituting from `azure-settings`, required, as every layer does.

ITS NAMESPACE HOLDS ONE IDENTITY. `chuggy-apply` enforces, audits and warns
`restricted`, and holds the service accounts `azure-applier` and `default`
and no third: whatever may create a pod there may run it as any account
there. Neither mounts an API token by default. `azure-applier` names the
client ID's setting, and asks for a token of 86400 seconds, the longest
Azure's workload identity takes, since Terraform presents the token it read
at a process's start whenever it next signs in.

IT MAY REWRITE THE SETTINGS AND NOTHING ELSE. Across everything the AKS entry
point renders, the only binding that reaches an account in `chuggy-apply`,
as a ServiceAccount subject there or through the groups
`system:serviceaccounts` and `system:serviceaccounts:chuggy-apply`, is the
RoleBinding of `azure-applier` in `flux-system` to ROLE, and it binds no other
subject. ROLE's one rule patches the ConfigMap `azure-settings` and nothing
else. `system:authenticated` and `system:unauthenticated` are granted no verb
beyond get, list and watch, as tests/aks-build-system.py holds for
`chuggy-build`.

NOTHING REACHES A POD THERE, AND A POD REACHES ONLY DNS AND HTTPS. Every pod
in the namespace is denied ingress, and allowed none; every egress rule names
its ports, and no port but 53 and 443; and no rule reaches the instance
metadata service's range or Azure's host address, 169.254.0.0/16 and
168.63.129.16.

`fabric-azure` IS `fabric`, KEEPING WHAT A RUN APPLIES. It reads the
repository and branch ../cluster/aks/bootstrap.yaml's `fabric` reads, keeps
/infra/azure/ and /cluster/aks/settings.py and nothing else, and no
Kustomization reads it.

WHAT THIS CANNOT SEE: that Azure honours the token-expiration annotation;
that the identity's federated subject is this account, which is the account
layer's to state (chuggy-ai/chuggy-azure); and a binding a HelmRelease
renders, which `kubectl kustomize` never shows.
"""

import importlib.util
import ipaddress
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
AKS = ROOT / "cluster" / "aks"
LAYER = "azure-apply"
NAMESPACE = "chuggy-apply"
ACCOUNT = "azure-applier"
ACCOUNTS = {ACCOUNT, "default"}
SETTINGS_CONFIGMAP = "azure-settings"
ROLE = ("Role", "flux-system", "azure-applier-writes-settings")
SOURCE = "fabric-azure"
KEPT = ["/*", "!/infra/azure/", "!/cluster/aks/settings.py"]
CLIENT_ID = "${AZURE_APPLIER_CLIENT_ID}"
TOKEN_LIFE = "86400"
GROUPS = {"system:serviceaccounts", f"system:serviceaccounts:{NAMESPACE}"}
EVERYONE = {"system:authenticated", "system:unauthenticated"}
READS = {"get", "list", "watch"}
PORTS = {53, 443}
METADATA = [ipaddress.ip_network("169.254.0.0/16"), ipaddress.ip_network("168.63.129.16/32")]
RESTRICTED = {
    f"pod-security.kubernetes.io/{mode}": "restricted" for mode in ("enforce", "audit", "warn")
}

# From the tree, not beside this file: a check runs this file alone.
_spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")
release_layer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_layer)

failures = []


def refuse(message):
    failures.append(message)


def key(document):
    metadata = document.get("metadata") or {}
    return (document.get("kind"), metadata.get("namespace"), metadata.get("name"))


# --- the layers -------------------------------------------------------------

layers = {}
try:
    declared = release_layer.kustomize(AKS / "flux")
except release_layer.Unrenderable as error:
    print(str(error), file=sys.stderr)
    raise SystemExit(1)
for layer in declared:
    if layer.get("kind") != "Kustomization":
        continue
    try:
        layers[layer["metadata"]["name"]] = (layer, release_layer.render(ROOT, layer))
    except release_layer.Unrenderable as error:
        refuse(str(error))

if LAYER not in layers:
    print(f"cluster/aks/flux declares no layer `{LAYER}`", file=sys.stderr)
    raise SystemExit(1)

spec = layers[LAYER][0].get("spec") or {}
if spec.get("sourceRef") != {"kind": "GitRepository", "name": "fabric"} or spec.get("path") != f"./cluster/aks/{LAYER}":
    refuse(f"layer {LAYER} applies {spec.get('sourceRef')} at {spec.get('path')}, not fabric at ./cluster/aks/{LAYER}")
if spec.get("dependsOn"):
    refuse(f"layer {LAYER} waits on {spec['dependsOn']}, and is a layer of its own")
if (spec.get("postBuild") or {}).get("substituteFrom") != [{"kind": "ConfigMap", "name": SETTINGS_CONFIGMAP}]:
    refuse(f"layer {LAYER} does not substitute from ConfigMap {SETTINGS_CONFIGMAP}, and only it, required")

layer = layers[LAYER][1]
everything = [document for _, rendered in layers.values() for document in rendered]
objects = {key(d): d for d in layer}

# --- the namespace and its accounts -----------------------------------------

namespace = objects.get(("Namespace", None, NAMESPACE))
if namespace is None:
    refuse(f"layer {LAYER} declares no Namespace {NAMESPACE}")
else:
    labels = (namespace.get("metadata") or {}).get("labels") or {}
    for label, value in RESTRICTED.items():
        if labels.get(label) != value:
            refuse(f"Namespace {NAMESPACE} does not set {label}: {value}")

accounts = {d["metadata"]["name"]: d for d in everything if key(d)[:2] == ("ServiceAccount", NAMESPACE)}
if set(accounts) != ACCOUNTS:
    refuse(f"{NAMESPACE} holds the service accounts {sorted(accounts)}, not {sorted(ACCOUNTS)}")
for name in sorted(ACCOUNTS & set(accounts)):
    if accounts[name].get("automountServiceAccountToken") is not False:
        refuse(f"ServiceAccount {NAMESPACE}/{name} does not set automountServiceAccountToken: false")
annotations = ((accounts.get(ACCOUNT) or {}).get("metadata") or {}).get("annotations") or {}
if annotations.get("azure.workload.identity/client-id") != CLIENT_ID:
    refuse(f"ServiceAccount {NAMESPACE}/{ACCOUNT} does not name {CLIENT_ID} as its identity")
if annotations.get("azure.workload.identity/service-account-token-expiration") != TOKEN_LIFE:
    refuse(f"ServiceAccount {NAMESPACE}/{ACCOUNT} does not ask for a token of {TOKEN_LIFE} seconds")

# --- what reaches an account there ------------------------------------------

roles = {key(d): d for d in everything if d.get("kind") in ("Role", "ClusterRole")}


def role_of(binding):
    reference = binding.get("roleRef") or {}
    scope = binding["metadata"].get("namespace") if reference.get("kind") == "Role" else None
    return (reference.get("kind"), scope, reference.get("name"))


reaching = []
for binding in everything:
    if binding.get("kind") not in ("RoleBinding", "ClusterRoleBinding"):
        continue
    where = f"{binding['kind']} {binding['metadata'].get('namespace', '')}/{binding['metadata']['name']}"
    for subject in binding.get("subjects") or []:
        kind, name = subject.get("kind"), subject.get("name")
        account_namespace = subject.get("namespace") or binding["metadata"].get("namespace")
        if (kind == "ServiceAccount" and account_namespace == NAMESPACE) or (kind == "Group" and name in GROUPS):
            reaching.append(binding)
        if kind == "Group" and name in EVERYONE:
            role = roles.get(role_of(binding))
            if role is None:
                refuse(f"{where} grants {name} {role_of(binding)}, which no layer renders")
            elif any(set(rule.get("verbs") or []) - READS for rule in role.get("rules") or []):
                refuse(f"{where} grants {name} more than get, list and watch")

if len(reaching) != 1:
    refuse(f"{len(reaching)} bindings reach an account in {NAMESPACE}, not one")
for binding in reaching:
    subjects = [
        (s.get("kind"), s.get("namespace") or binding["metadata"].get("namespace"), s.get("name"))
        for s in binding.get("subjects") or []
    ]
    if (binding.get("kind"), role_of(binding)) != ("RoleBinding", ROLE) or subjects != [("ServiceAccount", NAMESPACE, ACCOUNT)]:
        refuse(
            f"{binding['kind']} {binding['metadata'].get('namespace', '')}/{binding['metadata']['name']} "
            f"binds {subjects} to {role_of(binding)}, not {NAMESPACE}/{ACCOUNT} alone to {ROLE}"
        )

role = roles.get(ROLE)
if role is None:
    refuse(f"no layer renders {ROLE}")
elif role.get("rules") != [
    {"apiGroups": [""], "resources": ["configmaps"], "resourceNames": [SETTINGS_CONFIGMAP], "verbs": ["patch"]}
]:
    refuse(f"{ROLE} does not patch ConfigMap {SETTINGS_CONFIGMAP} alone: {role.get('rules')}")

# --- where a pod may go -----------------------------------------------------

policies = [d for d in everything if key(d)[:2] == ("NetworkPolicy", NAMESPACE)]
if not any(
    (p.get("spec") or {}).get("podSelector") == {} and "Ingress" in ((p.get("spec") or {}).get("policyTypes") or [])
    for p in policies
):
    refuse(f"no NetworkPolicy denies ingress to every pod in {NAMESPACE}")
if not any(
    (p.get("spec") or {}).get("podSelector") == {} and "Egress" in ((p.get("spec") or {}).get("policyTypes") or [])
    for p in policies
):
    refuse(f"no NetworkPolicy denies egress from every pod in {NAMESPACE}")


def reaches_metadata(peers):
    if not peers:
        return True
    for peer in peers:
        block = peer.get("ipBlock")
        if not block:
            continue
        cidr = ipaddress.ip_network(block["cidr"], strict=False)
        excepted = [ipaddress.ip_network(e, strict=False) for e in block.get("except") or []]
        for shut in METADATA:
            if shut.version == cidr.version and shut.overlaps(cidr) and not any(
                shut.version == e.version and shut.subnet_of(e) for e in excepted
            ):
                return True
    return False


for policy in policies:
    spec = policy.get("spec") or {}
    where = f"NetworkPolicy {NAMESPACE}/{policy['metadata']['name']}"
    if spec.get("ingress"):
        refuse(f"{where} lets something reach a pod in {NAMESPACE}")
    for rule in spec.get("egress") or []:
        ports = rule.get("ports") or []
        if not ports:
            refuse(f"{where} has an egress rule open on every port")
        for port in ports:
            if port.get("port") not in PORTS or "endPort" in port:
                refuse(f"{where} opens port {port.get('port')}{'-' + str(port['endPort']) if 'endPort' in port else ''}, not 53 or 443")
        if reaches_metadata(rule.get("to")):
            refuse(f"{where} has an egress rule reaching 169.254.0.0/16 or 168.63.129.16")

# --- the source a trigger will read -----------------------------------------

bootstrap = [d for d in yaml.safe_load_all((AKS / "bootstrap.yaml").read_text()) if d]
fabric = next((d for d in bootstrap if key(d) == ("GitRepository", "flux-system", "fabric")), None)
source = objects.get(("GitRepository", "flux-system", SOURCE))
if fabric is None:
    refuse("cluster/aks/bootstrap.yaml declares no GitRepository flux-system/fabric")
elif source is None:
    refuse(f"layer {LAYER} declares no GitRepository flux-system/{SOURCE}")
else:
    ours, theirs = source.get("spec") or {}, fabric.get("spec") or {}
    if (ours.get("url"), ours.get("ref")) != (theirs.get("url"), theirs.get("ref")):
        refuse(f"GitRepository {SOURCE} reads {ours.get('url')} at {ours.get('ref')}, not what `fabric` reads")
    kept = [line.strip() for line in (ours.get("ignore") or "").splitlines() if line.strip() and not line.strip().startswith("#")]
    if kept != KEPT:
        refuse(f"GitRepository {SOURCE} ignores {kept}, not {KEPT}")
    extra = set(ours) - {"interval", "url", "ref", "ignore"}
    if extra:
        refuse(f"GitRepository {SOURCE} sets {sorted(extra)}, which can change what it keeps")
for document in declared + everything:
    if document.get("kind") == "Kustomization" and ((document.get("spec") or {}).get("sourceRef") or {}).get("name") == SOURCE:
        refuse(f"Kustomization {document['metadata'].get('name')} reads {SOURCE}, which a trigger reads alone")

for failure in failures:
    print(failure, file=sys.stderr)
if failures:
    sys.exit(1)
print(f"AKS azure-apply: {NAMESPACE} holds {ACCOUNT} alone, which may patch {SETTINGS_CONFIGMAP} and nothing else")
