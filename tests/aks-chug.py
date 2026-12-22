#!/usr/bin/env python3
"""Refuse an orchestrator workload that reads its configuration from anywhere
but its Secret, or that could reach what its pod must not, read off what
`kubectl kustomize` renders from cluster/aks/chug/, with
cluster/aks/secrets/chug.yaml and infra/azure/chug.tf.

    aks-chug.py <repository root>

ITS IMAGE IS chug/server, the `chug-build` layer's, at one full commit:
every container's and init container's is
${REGISTRY_LOGIN_SERVER}/chug/server:<40 hex digits>, and all the same.

ITS CONFIGURATION IS ITS SECRET'S, READ-ONLY. The pod's one Secret volume is
`chug-server`, whose `config` it mounts as server.json; every container
mounts it read-only at /etc/chug, and none reads a Secret by env. That Secret
is the ClusterExternalSecret `chug-server`'s, of the vault's
`chug-server-config`, into `chug` alone; chug.tf declares that secret and
leaves it out of `chug_reads`, so the server's identity does not read it.

ITS IDENTITY, AND NO API TOKEN. The pod runs as the ServiceAccount `chug`,
annotated with CHUG_CLIENT_ID and labelled for workload identity, and neither
the pod nor the account mounts an API token.

ONE REPLICA, RECREATED, MIGRATED FIRST. One replica, the Recreate strategy;
its init containers are `migrate` alone, `migrate --config`, and its
containers `chug` alone, `serve --config`, both of /etc/chug/server.json.

ITS DATA ON A RETAINED ZRS DISK. The claim `chug-data` is ReadWriteOnce, of
managed-csi-zrs-retain, mounted at /var/lib/chuggy.

NO METADATA. No NetworkPolicy admits 169.254.0.0/16 or 168.63.129.16.

NOTHING OF app.chug.gy. Nothing rendered names it.

ITS TWO HOSTS. The Ingresses serve chug.chug.gy and next.chug.gy, each once,
every path of it to the Service `chug`'s port `http`, and nothing else; run
over broken copies too, each of which it must refuse. That next.chug.gy asks
the door first is tests/aks-door.py's.

WHAT THIS CANNOT SEE: that the image's commit has been built, that the vault
secret holds a configuration the server accepts, and that the server starts.
"""

import copy
import ipaddress
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
LAYER = ROOT / "cluster" / "aks" / "chug"
NAMESPACE = "chug"
SECRET = "chug-server"
VAULT_SECRET = "chug-server-config"
CONFIG = "/etc/chug/server.json"
IMAGE = re.compile(r"^\$\{REGISTRY_LOGIN_SERVER\}/chug/server:[0-9a-f]{40}$")
CONFIG_VOLUME = {
    "name": "config",
    "secret": {"secretName": SECRET, "defaultMode": 0o444, "items": [{"key": "config", "path": "server.json"}]},
}
CONFIG_MOUNT = {"name": "config", "mountPath": "/etc/chug", "readOnly": True}
HOSTS = ("chug.chug.gy", "next.chug.gy")
METADATA = (ipaddress.ip_network("169.254.0.0/16"), ipaddress.ip_network("168.63.129.16/32"))

failures = []


def refuse(message):
    failures.append(message)


rendered = subprocess.run(
    ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(LAYER)],
    capture_output=True,
    text=True,
)
if rendered.returncode != 0:
    print(f"cluster/aks/chug does not render: {rendered.stderr.strip()}", file=sys.stderr)
    raise SystemExit(1)
documents = [d for d in yaml.safe_load_all(rendered.stdout) if d]


def name(document):
    return f"{document['kind']} {document['metadata'].get('namespace')}/{document['metadata']['name']}"


def of(kind):
    return [d for d in documents if d["kind"] == kind]


for document in documents:
    if document["kind"] == "Namespace":
        if document["metadata"]["name"] != NAMESPACE:
            refuse(f"the layer makes the namespace {document['metadata']['name']}, not {NAMESPACE} alone")
    elif document["metadata"].get("namespace") != NAMESPACE:
        refuse(f"the layer renders {name(document)}, outside {NAMESPACE}")

# --- the Deployment ---------------------------------------------------------

deployments = of("Deployment")
if [d["metadata"]["name"] for d in deployments] != ["chug"]:
    refuse(f"the layer renders the Deployments {[d['metadata']['name'] for d in deployments]}, not chug alone")
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
(deployment,) = deployments
spec = deployment["spec"]
template = spec["template"]
pod = template["spec"]
inits, containers = pod.get("initContainers", []), pod.get("containers", [])
everyone = inits + containers

if spec.get("replicas") != 1 or spec.get("strategy") != {"type": "Recreate"}:
    refuse(f"chug runs {spec.get('replicas')} replicas by {spec.get('strategy')}, not one by Recreate")
if [c["name"] for c in inits] != ["migrate"] or inits[0].get("args") != ["migrate", "--config", CONFIG]:
    refuse(f"chug's init containers are {[(c['name'], c.get('args')) for c in inits]}, not migrate --config {CONFIG} alone")
if [c["name"] for c in containers] != ["chug"] or containers[0].get("args") != ["serve", "--config", CONFIG]:
    refuse(f"chug's containers are {[(c['name'], c.get('args')) for c in containers]}, not serve --config {CONFIG} alone")
images = {c.get("image") for c in everyone}
if len(images) != 1 or not all(IMAGE.match(i or "") for i in images):
    refuse(f"chug runs the images {sorted(map(str, images))}, not one chug/server at a full commit")
for container in everyone:
    if "command" in container:
        refuse(f"container {container['name']} replaces the image's entrypoint")

# --- its configuration ------------------------------------------------------

secret_volumes = [v for v in pod.get("volumes", []) if "secret" in v or "projected" in v]
if secret_volumes != [CONFIG_VOLUME]:
    refuse(f"chug's Secret volumes are {secret_volumes}, not {[CONFIG_VOLUME]}")
for container in everyone:
    mounts = [m for m in container.get("volumeMounts", []) if m["name"] == "config"]
    if mounts != [CONFIG_MOUNT]:
        refuse(f"container {container['name']} mounts the configuration as {mounts}, not read-only at /etc/chug")
    if any("valueFrom" in e for e in container.get("env", [])) or container.get("envFrom"):
        refuse(f"container {container['name']} reads its environment from elsewhere: a Secret is its file alone")
mapping = [
    d
    for d in yaml.safe_load_all((ROOT / "cluster" / "aks" / "secrets" / "chug.yaml").read_text())
    if d and d.get("kind") == "ClusterExternalSecret" and d["metadata"]["name"] == SECRET
]
external = mapping[0]["spec"] if mapping else {}
if (
    (external.get("externalSecretSpec") or {}).get("target", {}).get("name") != SECRET
    or (external.get("externalSecretSpec") or {}).get("data")
    != [{"secretKey": "config", "remoteRef": {"key": VAULT_SECRET}}]
    or external.get("namespaceSelectors") != [{"matchLabels": {"kubernetes.io/metadata.name": NAMESPACE}}]
):
    refuse(f"cluster/aks/secrets/chug.yaml does not map {VAULT_SECRET} alone into {SECRET}'s config, in {NAMESPACE} alone")
chug_tf = (ROOT / "infra" / "azure" / "chug.tf").read_text()
secrets = re.search(r"chug_secrets = toset\(\[(.*?)\]\)", chug_tf, re.S)
reads = re.search(r"chug_reads\s*=\s*setsubtract\(local\.chug_secrets, \[([^\]]*)\]\)", chug_tf)
if not secrets or f'"{VAULT_SECRET}"' not in secrets.group(1):
    refuse(f"infra/azure/chug.tf does not declare {VAULT_SECRET}")
if not reads or f'"{VAULT_SECRET}"' not in reads.group(1):
    refuse(f"infra/azure/chug.tf does not leave {VAULT_SECRET} out of chug_reads: the server's identity would read it")

# --- its identity -----------------------------------------------------------

accounts = {d["metadata"]["name"]: d for d in of("ServiceAccount")}
account = accounts.get("chug") or {}
if pod.get("serviceAccountName") != "chug":
    refuse(f"chug runs as {pod.get('serviceAccountName')}, not the ServiceAccount chug")
if (account.get("metadata") or {}).get("annotations") != {"azure.workload.identity/client-id": "${CHUG_CLIENT_ID}"}:
    refuse("the ServiceAccount chug is not annotated with CHUG_CLIENT_ID alone")
if (template["metadata"].get("labels") or {}).get("azure.workload.identity/use") != "true":
    refuse("chug's pod is not labelled for workload identity")
if pod.get("automountServiceAccountToken") is not False or any(
    a.get("automountServiceAccountToken") is not False for a in accounts.values()
):
    refuse("chug's pod or a ServiceAccount in the layer mounts an API token")

# --- its data ---------------------------------------------------------------

claims = {d["metadata"]["name"]: d["spec"] for d in of("PersistentVolumeClaim")}
claim = claims.get("chug-data") or {}
if list(claims) != ["chug-data"] or claim.get("storageClassName") != "managed-csi-zrs-retain" or claim.get(
    "accessModes"
) != ["ReadWriteOnce"]:
    refuse(f"the layer's claims are {claims}, not chug-data alone, ReadWriteOnce, of managed-csi-zrs-retain")
data = [v["name"] for v in pod.get("volumes", []) if (v.get("persistentVolumeClaim") or {}).get("claimName") == "chug-data"]
for container in containers:
    if not any(m["name"] in data and m["mountPath"] == "/var/lib/chuggy" for m in container.get("volumeMounts", [])):
        refuse(f"container {container['name']} does not mount chug-data at /var/lib/chuggy")

# --- egress -----------------------------------------------------------------

for network in METADATA:
    for policy in of("NetworkPolicy"):
        for rule in policy["spec"].get("egress", []):
            for peer in rule.get("to", []):
                block = peer.get("ipBlock")
                if not block:
                    continue
                # Two CIDR blocks either nest or are apart, so what the block
                # admits of the metadata range is the narrower of the two.
                cidr = ipaddress.ip_network(block["cidr"])
                if not cidr.overlaps(network):
                    continue
                admitted = network if network.subnet_of(cidr) else cidr
                excepted = [ipaddress.ip_network(e) for e in block.get("except", [])]
                if not any(admitted.subnet_of(e) for e in excepted):
                    refuse(f"{name(policy)} admits {network} through {block['cidr']}")
if not any("Egress" in p["spec"].get("policyTypes", []) and p["spec"].get("podSelector") == {} for p in of("NetworkPolicy")):
    refuse("no NetworkPolicy limits every pod's egress in the layer")

# --- nothing of app.chug.gy -------------------------------------------------

if "app.chug.gy" in rendered.stdout:
    refuse("the layer names app.chug.gy")

# --- its two hosts ----------------------------------------------------------


def misrouted(ingresses):
    """What the Ingresses serve, where it is not each of HOSTS, whole, to the
    Service `chug`; None where it is."""
    served = []
    for ingress in ingresses:
        if "defaultBackend" in ingress["spec"]:
            served.append((None, None, None, ingress["spec"]["defaultBackend"]))
        for rule in ingress["spec"].get("rules") or []:
            for path in (rule.get("http") or {}).get("paths") or [{}]:
                served.append((rule.get("host"), path.get("path"), path.get("pathType"), path.get("backend")))
    wanted = [(h, "/", "Prefix", {"service": {"name": "chug", "port": {"name": "http"}}}) for h in HOSTS]
    return None if sorted(served, key=str) == sorted(wanted, key=str) else served


def by_host(ingresses, host):
    return next(i for i in ingresses if i["spec"]["rules"][0]["host"] == host)


if served := misrouted(of("Ingress")):
    refuse(f"the layer's Ingresses serve {served}, not {' and '.join(HOSTS)} alone, each whole to the Service chug")
else:
    for breakage, change in (
        ("a third host", lambda i: by_host(i, HOSTS[0])["spec"]["rules"].append(
            dict(by_host(i, HOSTS[0])["spec"]["rules"][0], host="other.chug.gy"))),
        ("no next.chug.gy", lambda i: i.remove(by_host(i, HOSTS[1]))),
        ("every other host, by a default backend", lambda i: by_host(i, HOSTS[1])["spec"].update(
            defaultBackend={"service": {"name": "chug", "port": {"name": "http"}}})),
        ("next.chug.gy to another Service", lambda i: by_host(i, HOSTS[1])["spec"]["rules"][0]["http"]["paths"][0][
            "backend"]["service"].update(name="other")),
    ):
        copied = copy.deepcopy(of("Ingress"))
        change(copied)
        if not misrouted(copied):
            refuse(f"the Ingresses' hosts: the broken copy `{breakage}` is not refused")

if failures:
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
print(f"AKS chug: {deployment['metadata']['name']}, its configuration, identity, data, egress and hosts, held")
