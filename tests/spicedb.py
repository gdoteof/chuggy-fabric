#!/usr/bin/env python3
"""Refuse an AKS render where SpiceDB is not bounded as cluster/aks/spicedb/
and cluster/aks/spicedb-serve/ declare it: who reaches each deployment, what
each reaches, which secret each pod holds, and what keeps the read-only
deployment read-only; and where chuggy's side, cluster/aks/chuggy-apps/
spicedb.yaml and the release, does not hold its half: each caller let out to
its own deployment, the five processes SpiceDB is the access authority of,
the release's migration Job writing the schema, and the on-demand provision
Jobs as they are to be run.

    spicedb.py <repository root>

Every layer cluster/aks/flux/ declares is rendered as kustomize-controller
renders it (tests/aks-release-layer.py), chuggy's release included, since the
callers are its workloads.

WHO REACHES EACH SERVICE IS FOLDED OVER EVERY POLICY IN `spicedb` THAT SELECTS
ITS POD, as tests/keto.py folds Keto's: NetworkPolicies add up, so a second
policy opening a port leaves the first reading as it did. A peer in another
namespace is read as the rendered workloads it selects there, because that is
the question: a selector on a label two workloads carry admits both.
  - `spicedb:50051`, which writes, admits the API, the access plane, the
    release's migration Job and the two provision CronJobs in `chuggy`, and
    nothing else;
  - `spicedb-read:50051`, which only reads, the scheduler, the pool plane and
    the worker plane in `chuggy` and the site in `chug-gy`, and nothing else;
  - 9090 on both admits Prometheus alone, which the monitoring chart renders
    and this render does not, so it is held to its selector;
  - no other port is admitted, the namespace denies by default, in and out,
    and every pod's egress is the resolver and 5432 outside the cluster.
Each Service publishes 50051 alone, its target resolved to the container's
50051, which `--grpc-addr` binds and both probes ask with the kubelet's gRPC
probe.

EACH POD HOLDS ITS OWN SECRETS AND NO OTHER, each as a `SPICEDB_` variable:
the migration Job `migrate-dsn`, `spicedb_owner`'s; `spicedb` `dsn` and the
`spicedb-write` key; `spicedb-read` `read-dsn` and the `spicedb-read` key. No
`envFrom`, no secret volume, no secret in an argument or a literal value, and
the vault's template signs each DSN in as its role.

THE READ-ONLY DEPLOYMENT IS READ-ONLY BY ITS FLAGS: `--datastore-readonly`,
`--enable-revision-heartbeat=false` and a write pool of one, none held open;
the read-write one carries none of them.

AND EACH SERVER as cluster/aks/spicedb-serve/spicedb.yaml gives it: every command
names the postgres engine; one image, pinned by digest, in every pod, which
the layer's `force` reruns the migration on; the gateway, Watch, cluster
dispatch, telemetry and the release check off; JSON logs and metrics on 9090,
scraped by a ServiceMonitor; the four pods' pools at most 120 connections,
with no surge; pod security; memory requests, limits and a GOMEMLIMIT under
the limit that the caches, each sized outright, fit inside; no priority
class; two replicas each and a PodDisruptionBudget keeping one.

EACH CALLER IS LET OUT TO ITS OWN DEPLOYMENT AND NOT THE OTHER, folded over
every policy in its namespace that selects it for egress, the release's,
gtr's and AKS's alike: a writer, the release's migration Job among them,
reaches `spicedb` and a reader, the site in `chug-gy` among them,
`spicedb-read`, on 50051 alone, and neither reaches the other on any port. A caller no policy isolates for egress reaches everything, and is refused. The
provision pods reach nothing else but the resolver, Keto not at all.

THE FIVE SPICEDB IS THE AUTHORITY OF, AND KETO THE SHADOW, AND NO OTHER
PROCESS: the API and the access plane, which write, and the scheduler, the
pool plane and the worker plane, which read, each read under its own prefix.
No workload outside `spicedb` but those five, the provision CronJobs, the
release migration Job's schema container and the site sets a `CHUG_` variable
ending in ACCESS_SHADOW, ACCESS_AUTHORITY or a SPICEDB_ one. Each of the five sets
`<prefix>ACCESS_AUTHORITY=spicedb` and `<prefix>ACCESS_SHADOW=keto`, so going
back is a revert, and no `<prefix>SPICEDB_TIMEOUT_MS` or
`<prefix>KETO_TIMEOUT_MS`, so each bound is chuggy's default. Each holds
`<prefix>KETO_READ_URL`, and the API and the access plane, whose SpiceDB side
writes, `<prefix>KETO_WRITE_URL`, which the shadow is composed with:
tests/keto.py holds where they point. Its `<prefix>SPICEDB_ENDPOINT` names its role's
Service on the port it publishes, which its folded egress reaches; and its
`<prefix>SPICEDB_KEY_FILE` is a file of a read-only volume of its role's
Secret, and no volume or variable of its pod holds the other role's.

THE SITE READS `spicedb-read` AND NOTHING ELSE OF SPICEDB: its `web`
container sets CHUG_SITE_SPICEDB_ENDPOINT and CHUG_SITE_SPICEDB_KEY_FILE and
no other access variable, as chug.gy reads them. The endpoint names the
`spicedb-read` Service on the port it publishes, which its folded egress
reaches; the key file is a file of a read-only `spicedb-read` volume,
optional, because its Deployment is `Recreate` and a pod waiting on a
missing Secret would take the whole site down; and no volume or variable of
its pod holds `spicedb-write`. It is no shadow: its Keto URL stays gtr's,
which tests/keto.py holds.

THE PROVISION CRONJOBS ARE THE TWO THAT WRITE THE SCHEMA, each suspended,
labelled for the policies above, with the stand-in image: chuggy's API at the
digest of nothing, which an operator replaces with the live one. Each runs the
schema root as its package.json script does; its endpoint names the `spicedb`
Service on the port it publishes; its key file is a file of a read-only
`spicedb-write` volume. Only `spicedb-schema-force` sets
CHUG_PROVISION_SCHEMA_FORCE, and to `1`, and none CHUG_PROVISION_APPLY. No
workload runs the copy's root, which with SpiceDB the authority would remove
from it every grant Keto lacks.

THE RELEASE'S MIGRATION JOB WRITES THE SCHEMA: exactly one of its containers
runs the schema root, an init container named `spicedb-schema` after
`wait-for-postgres`, so before `migrate`, and not a sidecar. It has
`migrate`'s image, pull policy, security context and resources; its endpoint
names the `spicedb` Service on the port it publishes; its key file is a file
of a read-only `spicedb-write` volume; and it sets neither FORCE nor APPLY.

THE LAYERS ORDER THE SERVERS AFTER THEIR MIGRATION, AND A RELEASE AFTER THEM:
`spicedb` holds the migration Job and no Deployment; `spicedb-serve` holds
every Deployment in `spicedb` and waits on `spicedb`; `chuggy-migrate`, which
holds every chuggy release's migration, waits on `spicedb-serve` directly;
and `chuggy` waits on `chuggy-migrate`.

WHAT THIS CANNOT RESOLVE IT REFUSES: a peer that is a whole namespace or one
named other than by `kubernetes.io/metadata.name`, an element with no ports, a
named port or `endPort`, and a policy whose podSelector uses expressions. An
ipBlock is refused in SpiceDB's ingress. In a caller's egress, one whose
`except` covers the cluster's pod and service ranges (infra/azure/aks.tf),
as 10.0.0.0/8 does, reaches no pod and counts for nothing, with or without
ports; any other is refused.
"""

import importlib.util
import ipaddress
import re
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

import yaml

ROOT = Path(sys.argv[1]).resolve()
NAMESPACE = "spicedb"
NAMESPACE_LABEL = "kubernetes.io/metadata.name"
WORKLOADS = ("Pod", "Deployment", "ReplicaSet", "StatefulSet", "DaemonSet", "Job", "CronJob")

GRPC = 50051
METRICS = 9090
POSTGRES = 5432
MIGRATE = "spicedb-migrate"
WRITE = "spicedb"
READ = "spicedb-read"
SERVERS = (WRITE, READ)

CONTROL = "chuggy"
# The chug.gy site, a reader that is no shadow: (namespace, Deployment), its
# container and the two variables it reads SpiceDB by.
SITE = ("chug-gy", "chug-gy")
SITE_CONTAINER = "web"
SITE_ENDPOINT = "CHUG_SITE_SPICEDB_ENDPOINT"
SITE_KEY_FILE = "CHUG_SITE_SPICEDB_KEY_FILE"
SERVE_LAYER = "spicedb-serve"
RELEASE_MIGRATE_LAYER = "chuggy-migrate"
RELEASE_LAYER = "chuggy"

# The on-demand CronJobs in `chuggy`: name -> (root, the switches it sets).
SCHEMA_ROOT = "src/roots/provisionSpicedbSchema.ts"
COPY_ROOT = "src/roots/provisionSpicedbCopy.ts"
APPLY = "CHUG_PROVISION_APPLY"
FORCE = "CHUG_PROVISION_SCHEMA_FORCE"
PROVISION = {
    "spicedb-schema": (SCHEMA_ROOT, {}),
    "spicedb-schema-force": (SCHEMA_ROOT, {FORCE: "1"}),
}
PROVISION_LABELS = {"app": "chuggy-spicedb-provision"}
PROVISION_IMAGE = "${REGISTRY_LOGIN_SERVER}/chuggy/api@sha256:" + "0" * 64
ENDPOINT = "CHUG_PROVISION_SPICEDB_ENDPOINT"
KEY_FILE = "CHUG_PROVISION_SPICEDB_KEY_FILE"
# The release's migration Job writes the schema in the init container
# SCHEMA_INIT, after WAIT_INIT and before MIGRATE_CONTAINER.
SCHEMA_INIT = "spicedb-schema"
WAIT_INIT = "wait-for-postgres"
MIGRATE_CONTAINER = "migrate"

_spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")
release_layer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_layer)

# Who may reach each Service's gRPC port: (namespace, workload).
CALLERS = {
    WRITE: {(CONTROL, "chuggy-api"), (CONTROL, "chuggy-access-plane"), (CONTROL, release_layer.MIGRATE_JOB)}
    | {(CONTROL, name) for name in PROVISION},
    READ: {(CONTROL, "chuggy-scheduler"), (CONTROL, "chuggy-pool-plane"), (CONTROL, "chuggy-worker-plane"), SITE},
}
# The long-running processes SpiceDB is the authority of and Keto the shadow:
# Deployment -> (prefix, the server it calls). The Secret holding each
# server's key. The writers, which also hold Keto's write URL.
SHADOWS = {
    "chuggy-api": ("CHUG_API_", WRITE),
    "chuggy-access-plane": ("CHUG_ACCESS_PLANE_", WRITE),
    "chuggy-scheduler": ("CHUG_SCHEDULER_", READ),
    "chuggy-pool-plane": ("CHUG_POOL_PLANE_", READ),
    "chuggy-worker-plane": ("CHUG_WORKER_PLANE_", READ),
}
KEYS = {WRITE: "spicedb-write", READ: "spicedb-read"}
KETO_WRITERS = {"chuggy-api", "chuggy-access-plane"}
ACCESS_VARIABLE = re.compile(r"CHUG_\w*?(ACCESS_SHADOW|ACCESS_AUTHORITY|SPICEDB_\w+)")
PROMETHEUS = ("monitoring", (("app.kubernetes.io/name", "prometheus"),))
DNS = ("kube-system", (("k8s-app", "kube-dns"),))

# Every secret each pod holds: variable -> (Secret, key).
SECRETS = {
    MIGRATE: {"SPICEDB_DATASTORE_CONN_URI": ("spicedb", "migrate-dsn")},
    WRITE: {
        "SPICEDB_DATASTORE_CONN_URI": ("spicedb", "dsn"),
        "SPICEDB_GRPC_PRESHARED_KEY": ("spicedb-write", "key"),
    },
    READ: {
        "SPICEDB_DATASTORE_CONN_URI": ("spicedb", "read-dsn"),
        "SPICEDB_GRPC_PRESHARED_KEY": ("spicedb-read", "key"),
    },
}
# The role each DSN signs in as.
DSN_ROLES = {"migrate-dsn": "spicedb_owner", "dsn": "spicedb_app_login", "read-dsn": "spicedb_read_login"}
# Flags that carry a secret, and so may only arrive as environment.
SECRET_FLAGS = ("--datastore-conn-uri", "--grpc-preshared-key")

READ_ONLY = {
    "--datastore-readonly": "true",
    "--enable-revision-heartbeat": "false",
    "--datastore-conn-pool-write-max-open": "1",
    "--datastore-conn-pool-write-min-open": "0",
}
SERVE = {
    "--datastore-engine": "postgres",
    "--grpc-addr": f":{GRPC}",
    "--http-enabled": "false",
    "--dispatch-cluster-enabled": "false",
    "--datastore-disable-watch-support": "true",
    "--metrics-addr": f":{METRICS}",
    "--telemetry-endpoint": "",
    "--skip-release-check": "true",
    "--log-format": "json",
}
MIGRATE_ARGS = ["datastore", "migrate", "head"]
MIGRATE_FLAGS = {"--datastore-engine": "postgres", "--skip-release-check": "true", "--log-format": "json"}
CACHES = ("ns-cache", "dispatch-cache", "dispatch-cluster-cache", "lookup-resources-chunk-cache", "stored-schema-cache")
CONNECTION_LIMIT = 120
IMAGE = re.compile(r"authzed/spicedb:v1\.57\.2@sha256:[0-9a-f]{64}")

failures = []


def refuse(message):
    failures.append(message)
    print(f"FAIL {message}", file=sys.stderr)


# ------------------------------------------------------------- the render ----

flux = [d for d in release_layer.kustomize(ROOT / "cluster" / "aks" / "flux") if d]
layers = {d["metadata"]["name"]: d for d in flux if d.get("kind") == "Kustomization"}
rendered = {}
for name, layer in layers.items():
    try:
        rendered[name] = [d for d in release_layer.render(ROOT, layer) if d]
    except release_layer.Unrenderable as error:
        raise SystemExit(f"spicedb: {error}")
documents = [d for layer_documents in rendered.values() for d in layer_documents]

if layers.get(NAMESPACE) is None:
    raise SystemExit("spicedb: cluster/aks/flux/ declares no layer `spicedb`")
layer = layers[NAMESPACE]["spec"]
if layer.get("path") != "./cluster/aks/spicedb" or layer.get("force") is not True:
    refuse("the layer `spicedb` does not apply ./cluster/aks/spicedb with `force`, so a new version's migration is refused, not run")
if {"name": "postgres-setup"} not in (layer.get("dependsOn") or []):
    refuse("the layer `spicedb` does not wait on `postgres-setup`, whose Job makes its database")

def ns(document):
    return document["metadata"].get("namespace")


def of(kind, namespace=NAMESPACE):
    return {d["metadata"]["name"]: d for d in documents if d.get("kind") == kind and ns(d) == namespace}


def pod_spec(document):
    kind = document["kind"]
    if kind == "Pod":
        return document["metadata"].get("labels") or {}, document["spec"]
    if kind == "CronJob":
        template = document["spec"]["jobTemplate"]["spec"]["template"]
    else:
        template = document["spec"]["template"]
    return (template.get("metadata") or {}).get("labels") or {}, template["spec"]


def workloads(namespace):
    return {
        d["metadata"]["name"]: pod_spec(d)
        for d in documents
        if d.get("kind") in WORKLOADS and ns(d) == namespace
    }


def matches(selector, labels):
    for key, value in (selector.get("matchLabels") or {}).items():
        if labels.get(key) != value:
            return False
    for expression in selector.get("matchExpressions") or []:
        key, operator, values = expression["key"], expression["operator"], expression.get("values") or []
        if operator == "In" and labels.get(key) not in values:
            return False
        if operator == "NotIn" and key in labels and labels[key] in values:
            return False
        if operator == "Exists" and key not in labels:
            return False
        if operator == "DoesNotExist" and key in labels:
            return False
    return True


def containers(spec):
    return (spec.get("initContainers") or []) + (spec.get("containers") or [])


def flags(args, where):
    parsed = {}
    for arg in args:
        if not arg.startswith("--"):
            continue
        name, _, value = arg.partition("=")
        if "=" not in arg:
            value = "true"
        if name in parsed:
            refuse(f"{where} gives {name} twice")
        parsed[name] = value
    return parsed


def size(text):
    units = {"": 1, "B": 1, "Ki": 2**10, "KiB": 2**10, "Mi": 2**20, "MiB": 2**20, "Gi": 2**30, "GiB": 2**30}
    match = re.fullmatch(r"(\d+)([A-Za-z]*)", str(text))
    if not match or match.group(2) not in units:
        return None
    return int(match.group(1)) * units[match.group(2)]


# ------------------------------------------------------------- the layers ----

serve = (layers.get(SERVE_LAYER) or {}).get("spec")
if serve is None:
    refuse(f"cluster/aks/flux/ declares no layer `{SERVE_LAYER}`, so SpiceDB's servers wait on no migration")
elif {"name": NAMESPACE} not in (serve.get("dependsOn") or []) or serve.get("wait") is not True:
    refuse(f"the layer `{SERVE_LAYER}` does not wait on `{NAMESPACE}`, so a server may start before its migration has run")


def depends_on(name):
    return [entry["name"] for entry in ((layers.get(name) or {}).get("spec") or {}).get("dependsOn") or []]


if SERVE_LAYER not in depends_on(RELEASE_MIGRATE_LAYER):
    refuse(f"`{RELEASE_MIGRATE_LAYER}` does not wait on `{SERVE_LAYER}`, so a release may write its schema to no SpiceDB")
if RELEASE_MIGRATE_LAYER not in depends_on(RELEASE_LAYER):
    refuse(f"`{RELEASE_LAYER}` does not wait on `{RELEASE_MIGRATE_LAYER}`, so a release may roll before its schema is written")
for name, layer_documents in sorted(rendered.items()):
    for d in layer_documents:
        if d.get("kind") == "Job" and ns(d) == NAMESPACE and name != NAMESPACE:
            refuse(f"the layer `{name}` holds the Job {d['metadata']['name']}, which is `{NAMESPACE}`'s")
        if d.get("kind") == "Deployment" and ns(d) == NAMESPACE and name != SERVE_LAYER:
            refuse(f"the layer `{name}` holds the Deployment {d['metadata']['name']}, which waits on no migration there")
if not any(
    d.get("kind") == "Job" and ns(d) == NAMESPACE and d["metadata"]["name"] == MIGRATE
    for d in rendered.get(NAMESPACE, [])
):
    refuse(f"the layer `{NAMESPACE}` does not hold the migration Job {MIGRATE}")


pods = workloads(NAMESPACE)
deployments = of("Deployment")
policies = list(of("NetworkPolicy").values())
services = of("Service")

for name in (MIGRATE, *SERVERS):
    if name not in pods:
        raise SystemExit(f"spicedb: the render places no workload {name} in `{NAMESPACE}`")
for name in sorted(set(pods) - set(SECRETS)):
    refuse(f"{name} runs in `{NAMESPACE}`, which holds SpiceDB alone")
if of("Job").keys() != {MIGRATE}:
    refuse(f"`{NAMESPACE}`'s Jobs are {sorted(of('Job'))}, not {MIGRATE} alone")
for name in SERVERS:
    if name not in deployments:
        refuse(f"{name} is not a Deployment")

# --------------------------------------------------- policy: default deny ----

if not any(
    p["spec"].get("podSelector") == {}
    and set(p["spec"].get("policyTypes") or []) == {"Ingress", "Egress"}
    and not p["spec"].get("ingress")
    and not p["spec"].get("egress")
    for p in policies
):
    refuse(f"`{NAMESPACE}` has no policy denying every pod in and out by default")


def selecting(labels, direction):
    for policy in policies:
        spec = policy["spec"]
        types = spec.get("policyTypes") or (["Ingress"] + (["Egress"] if "egress" in spec else []))
        if direction not in types:
            continue
        selector = spec.get("podSelector") or {}
        if selector.get("matchExpressions"):
            refuse(f"policy {policy['metadata']['name']} selects by expression, which this does not resolve")
        if matches(selector, labels):
            yield policy


def element_ports(policy, element):
    ports = element.get("ports")
    if not ports:
        refuse(f"policy {policy['metadata']['name']} has an element on every port")
        return set()
    out = set()
    for port in ports:
        if "endPort" in port or not isinstance(port.get("port"), int):
            refuse(f"policy {policy['metadata']['name']} names a port this cannot read one number at a time: {port}")
            continue
        out.add((port.get("protocol", "TCP"), port["port"]))
    return out


def peer(policy, entry):
    """(namespace, selector labels) of a pod peer, or None, refused. A bare
    podSelector is the policy's own namespace."""
    name = policy["metadata"]["name"]
    if set(entry) - {"namespaceSelector", "podSelector"} or "podSelector" not in entry:
        refuse(f"policy {name} admits a peer that is not a set of pods: {entry}")
        return None
    pods_ = entry["podSelector"]
    if set(pods_) - {"matchLabels"} or not pods_.get("matchLabels"):
        refuse(f"policy {name} admits pods by a selector this does not resolve: {pods_}")
        return None
    namespace = ns(policy)
    if "namespaceSelector" in entry:
        selector = entry["namespaceSelector"]
        if set(selector) != {"matchLabels"} or set(selector["matchLabels"]) != {NAMESPACE_LABEL}:
            refuse(f"policy {name} names a namespace other than by {NAMESPACE_LABEL}: {selector}")
            return None
        namespace = selector["matchLabels"][NAMESPACE_LABEL]
    return namespace, tuple(sorted(pods_["matchLabels"].items()))


# ------------------------------------------------------ policy: ingress ----

for server in SERVERS:
    labels, _ = pods[server]
    admitted = {}
    for policy in selecting(labels, "Ingress"):
        for element in policy["spec"].get("ingress") or []:
            sources = element.get("from")
            if not sources:
                refuse(f"policy {policy['metadata']['name']} admits every source to {server}")
                continue
            for port in element_ports(policy, element):
                for entry in sources:
                    resolved = peer(policy, entry)
                    if resolved is not None:
                        admitted.setdefault(port, set()).add(resolved)
    for port in sorted(set(admitted) - {("TCP", GRPC), ("TCP", METRICS)}):
        refuse(f"{server} admits {port[0]} {port[1]}, which it serves nothing on")
    reached = set()
    for namespace, selector in admitted.get(("TCP", GRPC), set()):
        found = {
            (namespace, name)
            for name, (pod_labels, _) in workloads(namespace).items()
            if matches({"matchLabels": dict(selector)}, pod_labels)
        }
        if not found:
            refuse(f"{server}:{GRPC} admits {dict(selector)} in {namespace}, which selects no workload the render places there")
        reached |= found
    for caller in sorted(reached - CALLERS[server]):
        refuse(f"{server}:{GRPC} admits {caller[1]} in {caller[0]}, which is not one of its callers")
    for caller in sorted(CALLERS[server] - reached):
        refuse(f"{server}:{GRPC} does not admit {caller[1]} in {caller[0]}")
    scrapers = admitted.get(("TCP", METRICS), set())
    if scrapers != {PROMETHEUS}:
        refuse(f"{server}:{METRICS} admits {sorted(scrapers)}, not Prometheus alone")

    # The Service's port, resolved to the container's, is the one admitted.
    service = services.get(server)
    if service is None or service["spec"].get("selector") != labels:
        refuse(f"no Service {server} selects the {server} pods by their labels")
        continue
    ports = service["spec"].get("ports") or []
    if len(ports) != 1 or ports[0].get("port") != GRPC:
        refuse(f"Service {server} publishes {ports}, not {GRPC} alone")
        continue
    target = ports[0].get("targetPort", GRPC)
    _, spec = pods[server]
    numbers = {p.get("name"): p["containerPort"] for c in spec["containers"] for p in c.get("ports") or []}
    if numbers.get(target, target) != GRPC:
        refuse(f"Service {server}'s target {target!r} is not the container's {GRPC}")

# ------------------------------------------------------- policy: egress ----

DNS_PORTS = {("UDP", 53), ("TCP", 53)}
pod_cidr = re.search(r'pod_cidr\s*=\s*"([^"]+)"', (ROOT / "infra" / "azure" / "aks.tf").read_text())
service_cidr = re.search(r'service_cidr\s*=\s*"([^"]+)"', (ROOT / "infra" / "azure" / "aks.tf").read_text())
CLUSTER = {m.group(1) for m in (pod_cidr, service_cidr) if m}
if len(CLUSTER) != 2:
    refuse("infra/azure/aks.tf gives no pod and service range to hold egress against")
for name, (labels, _) in sorted(pods.items()):
    allowed = {"dns": False, "postgres": False}
    for policy in selecting(labels, "Egress"):
        for element in policy["spec"].get("egress") or []:
            targets = element.get("to")
            ports = element_ports(policy, element)
            if not targets:
                refuse(f"policy {policy['metadata']['name']} lets {name} reach anywhere")
                continue
            for entry in targets:
                if "ipBlock" in entry:
                    block = entry["ipBlock"]
                    if (
                        set(entry) == {"ipBlock"}
                        and block.get("cidr") == "0.0.0.0/0"
                        and set(block.get("except") or []) == CLUSTER
                        and ports == {("TCP", POSTGRES)}
                    ):
                        allowed["postgres"] = True
                        continue
                    refuse(f"policy {policy['metadata']['name']} lets {name} reach {block} on {sorted(ports)}")
                    continue
                if peer(policy, entry) == DNS and ports == DNS_PORTS:
                    allowed["dns"] = True
                    continue
                refuse(f"policy {policy['metadata']['name']} lets {name} reach {entry} on {sorted(ports)}")
    for what, held in allowed.items():
        if not held:
            refuse(f"{name} cannot reach {what}")

# ------------------------------------------------------------- secrets ----

for name, (_, spec) in sorted(pods.items()):
    expected = SECRETS.get(name, {})
    held = {}
    for volume in spec.get("volumes") or []:
        if "secret" in volume or "projected" in volume:
            refuse(f"{name} mounts a secret volume, {volume['name']}")
    for container in containers(spec):
        where = f"{name}/{container['name']}"
        if container.get("envFrom"):
            refuse(f"{where} takes whole objects into its environment")
        for arg in (container.get("command") or []) + (container.get("args") or []):
            if "$(" in arg or arg.split("=", 1)[0] in SECRET_FLAGS:
                refuse(f"{where} carries a secret in an argument: {arg.split('=', 1)[0]}")
        for entry in container.get("env") or []:
            value = str(entry.get("value", ""))
            if "://" in value or entry["name"] in ("SPICEDB_DATASTORE_CONN_URI", "SPICEDB_GRPC_PRESHARED_KEY") and "value" in entry:
                refuse(f"{where} writes {entry['name']} in the manifest")
            ref = (entry.get("valueFrom") or {}).get("secretKeyRef")
            if ref is None:
                continue
            if not entry["name"].startswith("SPICEDB_"):
                refuse(f"{where} takes {ref['name']}/{ref['key']} as {entry['name']}, which SpiceDB does not read")
            held[entry["name"]] = (ref["name"], ref["key"])
    for variable, ref in sorted(held.items()):
        if ref == ("spicedb", "migrate-dsn") and name != MIGRATE:
            refuse(f"the owner's DSN, spicedb/migrate-dsn, reaches {name}, which serves")
        elif expected.get(variable) != ref:
            refuse(f"{name} takes {ref[0]}/{ref[1]} as {variable}, where it takes {expected.get(variable)}")
    for variable in sorted(set(expected) - set(held)):
        refuse(f"{name} does not take {variable} from {expected[variable][0]}/{expected[variable][1]}")

secret = next(
    (d for d in documents if d.get("kind") == "ClusterExternalSecret" and d["metadata"]["name"] == "spicedb"),
    None,
)
template = (((secret or {}).get("spec", {}).get("externalSecretSpec", {}).get("target") or {}).get("template") or {})
for key, role in DSN_ROLES.items():
    dsn = (template.get("data") or {}).get(key, "")
    if urlsplit(dsn).username != role or not dsn.endswith("/spicedb?sslmode=require"):
        refuse(f"the vault's template writes {key} for {urlsplit(dsn).username!r} or another database, not {role} on spicedb")

# ------------------------------------------------------------- servers ----

images = set()
connections = 0
for name, (_, spec) in sorted(pods.items()):
    where = name
    if spec.get("automountServiceAccountToken") is not False:
        refuse(f"{where} mounts a service-account token")
    if spec.get("priorityClassName"):
        refuse(f"{where} carries priority class {spec['priorityClassName']}")
    context = spec.get("securityContext") or {}
    if context.get("runAsNonRoot") is not True or (context.get("seccompProfile") or {}).get("type") != "RuntimeDefault":
        refuse(f"{where} is not non-root under RuntimeDefault seccomp")
    for container in containers(spec):
        images.add(container.get("image"))
        security = container.get("securityContext") or {}
        if (
            security.get("allowPrivilegeEscalation") is not False
            or security.get("readOnlyRootFilesystem") is not True
            or (security.get("capabilities") or {}).get("drop") != ["ALL"]
        ):
            refuse(f"{where}/{container['name']} may escalate, write its root or keep a capability")
        if container.get("command"):
            refuse(f"{where}/{container['name']} replaces the image's `spicedb` entrypoint")
        args = container.get("args") or []
        given = flags(args, where)
        if given.get("--datastore-engine") != "postgres":
            refuse(f"{where} does not name --datastore-engine=postgres, and SpiceDB's default is memory")
        resources = container.get("resources") or {}
        request = size((resources.get("requests") or {}).get("memory"))
        limit = size((resources.get("limits") or {}).get("memory"))
        if request is None or limit is None:
            refuse(f"{where} has no memory request or limit")
        if name == MIGRATE:
            if args[:3] != MIGRATE_ARGS:
                refuse(f"{where} runs {args[:3]}, not {MIGRATE_ARGS}")
            for flag, value in MIGRATE_FLAGS.items():
                if given.get(flag) != value:
                    refuse(f"{where} does not give {flag}={value}")
            continue
        if args[:1] != ["serve"]:
            refuse(f"{where} runs {args[:1]}, not serve")
        for flag, value in SERVE.items():
            if given.get(flag) != value:
                refuse(f"{where} gives {flag}={given.get(flag)!r}, not {value!r}")
        for flag, value in READ_ONLY.items():
            if name == READ and given.get(flag) != value:
                refuse(f"{READ} gives {flag}={given.get(flag)!r}, not {value!r}, so it is not read-only")
        if name == WRITE and given.get("--datastore-readonly", "false") != "false":
            refuse(f"{WRITE} is read-only")
        env = {e["name"]: e.get("value") for e in container.get("env") or []}
        memlimit = size(env.get("GOMEMLIMIT"))
        if memlimit is None or limit is None or memlimit >= limit:
            refuse(f"{where}'s GOMEMLIMIT {env.get('GOMEMLIMIT')!r} is not under its limit")
        caches = [size(given.get(f"--{cache}-max-cost")) for cache in CACHES]
        if None in caches:
            refuse(f"{where} does not size each of {CACHES} outright")
        elif memlimit is not None and sum(caches) >= memlimit:
            refuse(f"{where}'s caches, {sum(caches)} bytes, do not fit in its GOMEMLIMIT")
        declared = {p["containerPort"] for p in container.get("ports") or []}
        if declared != {GRPC, METRICS}:
            refuse(f"{where} declares ports {sorted(declared)}, not {GRPC} and {METRICS}")
        for probe in ("readinessProbe", "livenessProbe"):
            if ((container.get(probe) or {}).get("grpc") or {}).get("port") != GRPC:
                refuse(f"{where}'s {probe} is not the kubelet's gRPC probe on {GRPC}")
        deployment = deployments.get(name)
        if deployment is None:
            continue
        replicas = deployment["spec"].get("replicas", 1)
        if replicas != 2:
            refuse(f"{name} runs {replicas} replicas, not 2")
        strategy = deployment["spec"].get("strategy") or {}
        if strategy.get("type") != "RollingUpdate" or (strategy.get("rollingUpdate") or {}).get("maxSurge") != 0:
            refuse(f"{name} may surge a pod over its replicas, and its connections with it")
        pool = 0
        for flag in ("--datastore-conn-pool-read-max-open", "--datastore-conn-pool-write-max-open"):
            if not str(given.get(flag, "")).isdigit():
                refuse(f"{where} does not state {flag}")
                continue
            pool += int(given[flag])
        connections += replicas * pool

if len(images) != 1 or not IMAGE.fullmatch(next(iter(images))):
    refuse(f"SpiceDB's pods run {sorted(map(str, images))}, not one image, v1.57.2 by digest")
if connections > CONNECTION_LIMIT:
    refuse(f"the deployments hold {connections} connections, over {CONNECTION_LIMIT}")

# ---------------------------------------------- disruption and scraping ----

budgets = of("PodDisruptionBudget")
for server in SERVERS:
    labels, _ = pods[server]
    if not any(
        b["spec"].get("minAvailable") == 1 and matches(b["spec"].get("selector") or {}, labels)
        for b in budgets.values()
    ):
        refuse(f"no PodDisruptionBudget keeps one {server} pod through a drain")

monitors = [
    d for d in documents
    if d.get("kind") == "ServiceMonitor" and NAMESPACE in ((d["spec"].get("namespaceSelector") or {}).get("matchNames") or [])
]
for server in SERVERS:
    labels, _ = pods[server]
    scraped = False
    for service in services.values():
        ports = service["spec"].get("ports") or []
        if service["spec"].get("selector") != labels or [p.get("port") for p in ports] != [METRICS]:
            continue
        for monitor in monitors:
            if (
                ns(monitor) == "monitoring"
                and (monitor["metadata"].get("labels") or {}).get("release") == "kube-prometheus-stack"
                and matches(monitor["spec"].get("selector") or {}, service["metadata"].get("labels") or {})
                and any(e.get("port") == ports[0].get("name") for e in monitor["spec"].get("endpoints") or [])
            ):
                scraped = True
    if not scraped:
        refuse(f"no ServiceMonitor scrapes {server}'s metrics on {METRICS}")

# --------------------------------------------- the callers' own egress ----


def blind(entry):
    """Whether an egress ipBlock reaches no pod or Service address: its
    `except` covers each of the cluster's ranges."""
    block = entry.get("ipBlock") or {}
    try:
        excepted = [ipaddress.ip_network(e) for e in block.get("except") or []]
        ranges = [ipaddress.ip_network(c) for c in CLUSTER]
    except ValueError:
        return False
    return set(entry) == {"ipBlock"} and bool(ranges) and all(
        any(r.version == e.version and r.subnet_of(e) for e in excepted) for r in ranges
    )


def egress_reach(namespace, labels, where):
    """Every rendered workload a pod reaches, as (namespace, name) -> ports,
    folded over every policy in NAMESPACE that selects it for egress, and the
    number of ipBlocks that counted for nothing. None, refused, when no policy
    isolates it."""
    selected = []
    for policy in (d for d in documents if d.get("kind") == "NetworkPolicy" and ns(d) == namespace):
        spec = policy["spec"]
        types = spec.get("policyTypes") or (["Ingress"] + (["Egress"] if "egress" in spec else []))
        selector = spec.get("podSelector") or {}
        if "Egress" not in types:
            continue
        if selector.get("matchExpressions"):
            refuse(f"policy {policy['metadata']['name']} selects by expression, which this does not resolve")
        if matches(selector, labels):
            selected.append(policy)
    if not selected:
        refuse(f"no policy isolates {where} for egress, so it reaches every pod")
        return None, 0
    reach, blocks = {}, 0
    for policy in selected:
        for element in policy["spec"].get("egress") or []:
            targets = element.get("to")
            if not targets:
                refuse(f"policy {policy['metadata']['name']} lets {where} reach anywhere")
                continue
            pod_peers = []
            for entry in targets:
                if "ipBlock" not in entry:
                    pod_peers.append(entry)
                elif blind(entry):
                    blocks += 1
                else:
                    refuse(f"policy {policy['metadata']['name']} lets {where} reach {entry['ipBlock']}, which may hold a pod")
            if not pod_peers:
                continue
            ports = element_ports(policy, element)
            for entry in pod_peers:
                resolved = peer(policy, entry)
                if resolved is None:
                    continue
                peer_namespace, selector = resolved
                for name, (pod_labels, _) in workloads(peer_namespace).items():
                    if matches({"matchLabels": dict(selector)}, pod_labels):
                        reach.setdefault((peer_namespace, name), set()).update(ports)
    return reach, blocks


control = workloads(CONTROL)
reaches = {}
for server in SERVERS:
    for namespace, caller in sorted(CALLERS[server]):
        placed = workloads(namespace)
        if caller not in placed:
            refuse(f"the render places no workload {caller} in `{namespace}`, which calls {server}")
            continue
        labels, _ = placed[caller]
        reach, blocks = egress_reach(namespace, labels, caller)
        reaches[(namespace, caller)] = reach
        if reach is None:
            continue
        servers = {name: ports for (n, name), ports in reach.items() if n == NAMESPACE}
        if servers.get(server) != {("TCP", GRPC)}:
            refuse(f"{caller}'s egress reaches {server} on {sorted(servers.get(server, []))}, not TCP {GRPC} alone")
        for other in sorted(set(servers) - {server}):
            refuse(f"{caller}'s egress reaches {other} in `{NAMESPACE}` on {sorted(servers[other])}, where it calls {server} alone")
        if caller in PROVISION:
            for elsewhere in sorted(set(reach) - {(NAMESPACE, server)}):
                refuse(f"{caller}'s egress reaches {elsewhere[1]} in `{elsewhere[0]}`, beside {server}")
            if blocks:
                refuse(f"{caller}'s egress reaches addresses outside the cluster, which it has no use for")

# ------------------------------------------------- the provision CronJobs ----


def reads_key(container, spec, key_file, secret_name):
    """Whether KEY_FILE is the key of a read-only volume of SECRET_NAME that
    CONTAINER mounts."""
    key_file = PurePosixPath(key_file or "/")
    mounts = [m for m in container.get("volumeMounts") or [] if m.get("mountPath") == str(key_file.parent)]
    volumes = {v["name"]: v for v in spec.get("volumes") or []}
    secret = (volumes.get(mounts[0]["name"]) or {}).get("secret") if len(mounts) == 1 else None
    return (
        secret is not None
        and mounts[0].get("readOnly") is True
        and secret.get("secretName") == secret_name
        and {"key": "key", "path": key_file.name} in (secret.get("items") or [])
    )


def holds_other(name, spec, other):
    """Refuse each volume or variable of SPEC's pod holding the Secret OTHER."""
    for volume in spec.get("volumes") or []:
        held = [(volume.get("secret") or {}).get("secretName")] + [
            (source.get("secret") or {}).get("name") for source in (volume.get("projected") or {}).get("sources") or []
        ]
        if other in held:
            refuse(f"{name} mounts {other}, the key of the server it does not call")
    for each in containers(spec):
        for entry in each.get("env") or []:
            if ((entry.get("valueFrom") or {}).get("secretKeyRef") or {}).get("name") == other:
                refuse(f"{name}/{each['name']} takes {other}, the key of the server it does not call, as {entry['name']}")
        for source in each.get("envFrom") or []:
            if (source.get("secretRef") or {}).get("name") == other:
                refuse(f"{name}/{each['name']} takes {other} whole, the key of the server it does not call")


def runs(container, root):
    return container.get("command") == ["node", "--experimental-strip-types", root] and not container.get("args")


cronjobs = of("CronJob", CONTROL)
for name in sorted(n for n, (labels, _) in control.items() if matches({"matchLabels": PROVISION_LABELS}, labels)):
    if name not in PROVISION:
        refuse(f"{name} in `{CONTROL}` carries {PROVISION_LABELS}, which lets it out to {WRITE}")
for namespace in sorted({ns(d) for d in documents if d.get("kind") in WORKLOADS}, key=str):
    for name, (_, spec) in sorted(workloads(namespace).items()):
        for container in containers(spec):
            if COPY_ROOT in (container.get("command") or []) + (container.get("args") or []):
                refuse(f"{name}/{container['name']} in `{namespace}` runs {COPY_ROOT}, which now removes from SpiceDB every grant Keto lacks")
endpoint_port = ((services.get(WRITE) or {}).get("spec", {}).get("ports") or [{}])[0].get("port")
for name, (root, switches) in sorted(PROVISION.items()):
    cronjob = cronjobs.get(name)
    if cronjob is None:
        refuse(f"the render places no CronJob {name} in `{CONTROL}`")
        continue
    labels, spec = pod_spec(cronjob)
    if cronjob["spec"].get("suspend") is not True:
        refuse(f"{name} is not suspended, so its schedule runs it")
    if not matches({"matchLabels": PROVISION_LABELS}, labels):
        refuse(f"{name}'s pods do not carry {PROVISION_LABELS}, which the policies let out and SpiceDB admits")
    if spec.get("automountServiceAccountToken") is not False:
        refuse(f"{name} mounts a service-account token")
    if len(spec.get("containers") or []) != 1 or spec.get("initContainers"):
        refuse(f"{name} runs other than one container")
        continue
    container = spec["containers"][0]
    if container.get("image") != PROVISION_IMAGE:
        refuse(f"{name} names the image {container.get('image')!r}, not the stand-in {PROVISION_IMAGE}")
    if not runs(container, root):
        refuse(f"{name} runs {container.get('command')} {container.get('args') or ''}, not {root} as its script runs it")
    entries = container.get("env") or []
    env = {e["name"]: e.get("value") for e in entries}
    if len(env) != len(entries) or any("valueFrom" in e for e in entries):
        refuse(f"{name} names a variable twice or takes one from an object")
    for switch in (APPLY, FORCE):
        if switch in switches and env.get(switch) != switches[switch]:
            refuse(f"{name} sets {switch}={env.get(switch)!r}, not {switches[switch]!r}")
        if switch not in switches and switch in env:
            refuse(f"{name} sets {switch}, which only {[n for n, (_, w) in PROVISION.items() if switch in w] or 'no CronJob'} may")
    target = urlsplit(f"//{env.get(ENDPOINT, '')}")
    if target.hostname != f"{WRITE}.{NAMESPACE}.svc.cluster.local" or target.port != endpoint_port:
        refuse(f"{name}'s {ENDPOINT} {env.get(ENDPOINT)!r} is not the {WRITE} Service on {endpoint_port}")
    if not reads_key(container, spec, env.get(KEY_FILE), KEYS[WRITE]):
        refuse(f"{name}'s {KEY_FILE} {env.get(KEY_FILE)!r} is not the key of a read-only {KEYS[WRITE]} volume")

# ------------------------------------ the release's migration writes the schema ----

migrate_job = next(
    (
        d for d in rendered.get(RELEASE_MIGRATE_LAYER, [])
        if d.get("kind") == "Job" and ns(d) == CONTROL and d["metadata"]["name"] == release_layer.MIGRATE_JOB
    ),
    None,
)
schema_init = None
if migrate_job is None:
    refuse(f"the layer `{RELEASE_MIGRATE_LAYER}` holds no Job {release_layer.MIGRATE_JOB} in `{CONTROL}`")
else:
    _, spec = pod_spec(migrate_job)
    where = f"Job {release_layer.MIGRATE_JOB}"
    inits = spec.get("initContainers") or []
    mains = {c["name"]: c for c in spec.get("containers") or []}
    writers = [c for c in containers(spec) if SCHEMA_ROOT in (c.get("command") or []) + (c.get("args") or [])]
    if len(writers) != 1 or not any(c is writers[0] for c in inits):
        refuse(f"{where} runs {SCHEMA_ROOT} in {[c['name'] for c in writers]}, not in one init container")
    else:
        schema_init = writers[0]
    migrate = mains.get(MIGRATE_CONTAINER)
    if migrate is None:
        refuse(f"{where} runs no container {MIGRATE_CONTAINER}")
    if schema_init is not None and migrate is not None:
        names = [c["name"] for c in inits]
        if schema_init["name"] != SCHEMA_INIT:
            refuse(f"{where} writes the schema in {schema_init['name']}, not {SCHEMA_INIT}")
        if WAIT_INIT not in names or names.index(WAIT_INIT) > names.index(schema_init["name"]):
            refuse(f"{where}'s init containers are {names}: the schema is not written after {WAIT_INIT}")
        if schema_init.get("restartPolicy"):
            refuse(f"{where}/{schema_init['name']} restarts, so it is a sidecar and gates nothing")
        if not runs(schema_init, SCHEMA_ROOT):
            refuse(f"{where}/{schema_init['name']} runs {schema_init.get('command')}, not {SCHEMA_ROOT} as its script runs it")
        for field in ("image", "imagePullPolicy", "securityContext", "resources"):
            if schema_init.get(field) != migrate.get(field):
                refuse(f"{where}/{schema_init['name']}'s {field} is {schema_init.get(field)!r}, not {MIGRATE_CONTAINER}'s {migrate.get(field)!r}")
        entries = schema_init.get("env") or []
        env = {e["name"]: e.get("value") for e in entries}
        if len(env) != len(entries) or any("valueFrom" in e for e in entries):
            refuse(f"{where}/{schema_init['name']} names a variable twice or takes one from an object")
        for switch in (APPLY, FORCE):
            if switch in env:
                refuse(f"{where}/{schema_init['name']} sets {switch}, and a release never forces its schema")
        target = urlsplit(f"//{env.get(ENDPOINT, '')}")
        if target.hostname != f"{WRITE}.{NAMESPACE}.svc.cluster.local" or target.port != endpoint_port:
            refuse(f"{where}/{schema_init['name']}'s {ENDPOINT} {env.get(ENDPOINT)!r} is not the {WRITE} Service on {endpoint_port}")
        if not reads_key(schema_init, spec, env.get(KEY_FILE), KEYS[WRITE]):
            refuse(f"{where}/{schema_init['name']}'s {KEY_FILE} {env.get(KEY_FILE)!r} is not the key of a read-only {KEYS[WRITE]} volume")

# ---------------------------- the processes SpiceDB is the authority of ----

for namespace in sorted({ns(d) for d in documents if d.get("kind") in WORKLOADS} - {NAMESPACE}, key=str):
    for name, (_, spec) in sorted(workloads(namespace).items()):
        if namespace == CONTROL and (name in SHADOWS or name in PROVISION):
            continue
        for container in containers(spec):
            if container is schema_init:
                continue
            site = (namespace, name) == SITE and any(c is container for c in spec.get("containers") or []) and container["name"] == SITE_CONTAINER
            for entry in container.get("env") or []:
                if site and entry["name"] in (SITE_ENDPOINT, SITE_KEY_FILE):
                    continue
                if ACCESS_VARIABLE.fullmatch(entry["name"]):
                    refuse(f"{name}/{container['name']} in `{namespace}` sets {entry['name']}, and only {sorted(SHADOWS)} and the schema's writers call SpiceDB")

for name, (prefix, server) in sorted(SHADOWS.items()):
    if name not in control or name not in of("Deployment", CONTROL):
        refuse(f"the render places no Deployment {name} in `{CONTROL}`, whose access authority is {server}")
        continue
    if (CONTROL, name) not in CALLERS[server]:
        refuse(f"{name} calls {server}, which does not admit it")
    _, spec = control[name]
    for container in containers(spec):
        for entry in container.get("env") or []:
            if ACCESS_VARIABLE.fullmatch(entry["name"]) and (
                container is not spec["containers"][0] or not entry["name"].startswith(prefix)
            ):
                refuse(f"{name}/{container['name']} sets {entry['name']}, which its process does not read as {prefix}")
    container = spec["containers"][0]
    entries = [e for e in container.get("env") or [] if e["name"].startswith(prefix)]
    env = {e["name"]: e.get("value") for e in entries}
    if len(env) != len(entries) or any("valueFrom" in e for e in entries if ACCESS_VARIABLE.fullmatch(e["name"])):
        refuse(f"{name} names one of its {prefix} variables twice, or takes its access settings from an object")
    for variable, value in (("ACCESS_AUTHORITY", "spicedb"), ("ACCESS_SHADOW", "keto")):
        if env.get(f"{prefix}{variable}") != value:
            refuse(f"{name} sets {prefix}{variable}={env.get(f'{prefix}{variable}')!r}, not {value!r}")
    for unset in ("SPICEDB_TIMEOUT_MS", "KETO_TIMEOUT_MS"):
        if f"{prefix}{unset}" in env:
            refuse(f"{name} sets {prefix}{unset}, so its calls are not bounded by chuggy's default")
    for keto in ("KETO_READ_URL", "KETO_WRITE_URL") if name in KETO_WRITERS else ("KETO_READ_URL",):
        if not env.get(f"{prefix}{keto}"):
            refuse(f"{name} sets no {prefix}{keto}, which its Keto shadow is composed with")
    endpoint = env.get(f"{prefix}SPICEDB_ENDPOINT") or ""
    published = ((services.get(server) or {}).get("spec", {}).get("ports") or [{}])[0].get("port")
    target = urlsplit(f"//{endpoint}")
    try:
        port = target.port
    except ValueError:
        port = None
    if target.hostname != f"{server}.{NAMESPACE}.svc.cluster.local" or port != published:
        refuse(f"{name}'s {prefix}SPICEDB_ENDPOINT {endpoint!r} is not the {server} Service on {published}")
    reach = reaches.get((CONTROL, name)) or {}
    if ("TCP", port) not in reach.get((NAMESPACE, server), set()):
        refuse(f"{name}'s {prefix}SPICEDB_ENDPOINT reaches {server} on {port}, which its egress does not let it out to")
    key_variable = f"{prefix}SPICEDB_KEY_FILE"
    key_file = PurePosixPath(env.get(key_variable) or "/")
    volumes = {v["name"]: v for v in spec.get("volumes") or []}
    mounts = [m for m in container.get("volumeMounts") or [] if m.get("mountPath") == str(key_file.parent)]
    secret = (volumes.get(mounts[0]["name"]) or {}).get("secret") if len(mounts) == 1 else None
    if (
        secret is None
        or mounts[0].get("readOnly") is not True
        or secret.get("secretName") != KEYS[server]
        or {"key": "key", "path": key_file.name} not in (secret.get("items") or [])
    ):
        refuse(f"{name}'s {key_variable} {env.get(key_variable)!r} is not the key of a read-only {KEYS[server]} volume its pod mounts")
    holds_other(name, spec, next(KEYS[s] for s in SERVERS if s != server))

# ------------------------------------------------------------- the site ----

site_namespace, site_name = SITE
site_deployment = of("Deployment", site_namespace).get(site_name)
if site_deployment is None:
    refuse(f"the render places no Deployment {site_name} in `{site_namespace}`, which reads {READ}")
else:
    _, spec = pod_spec(site_deployment)
    container = next((c for c in spec.get("containers") or [] if c["name"] == SITE_CONTAINER), {})
    entries = [e for e in container.get("env") or [] if e["name"] in (SITE_ENDPOINT, SITE_KEY_FILE)]
    env = {e["name"]: e.get("value") for e in entries}
    if len(env) != len(entries) or any("valueFrom" in e for e in entries):
        refuse(f"{site_name}/{SITE_CONTAINER} names a SpiceDB variable twice, or takes one from an object")
    published = ((services.get(READ) or {}).get("spec", {}).get("ports") or [{}])[0].get("port")
    endpoint = env.get(SITE_ENDPOINT) or ""
    target = urlsplit(f"//{endpoint}")
    try:
        port = target.port
    except ValueError:
        port = None
    if target.hostname != f"{READ}.{NAMESPACE}.svc.cluster.local" or port != published:
        refuse(f"{site_name}'s {SITE_ENDPOINT} {endpoint!r} is not the {READ} Service on {published}")
    if ("TCP", port) not in (reaches.get(SITE) or {}).get((NAMESPACE, READ), set()):
        refuse(f"{site_name}'s {SITE_ENDPOINT} reaches {READ} on {port}, which its egress does not let it out to")
    if not reads_key(container, spec, env.get(SITE_KEY_FILE), KEYS[READ]):
        refuse(f"{site_name}'s {SITE_KEY_FILE} {env.get(SITE_KEY_FILE)!r} is not the key of a read-only {KEYS[READ]} volume")
    elif not any(
        (v.get("secret") or {}).get("secretName") == KEYS[READ] and v["secret"].get("optional") is True
        for v in spec.get("volumes") or []
    ):
        refuse(f"{site_name}'s {KEYS[READ]} volume is not optional, so a missing Secret holds its `Recreate` rollout, and the whole site, down")
    holds_other(site_name, spec, KEYS[WRITE])

for failure in failures:
    print(failure, file=sys.stderr)
if failures:
    sys.exit(1)
print(
    f"spicedb: {len(pods)} workloads in {NAMESPACE}, {connections} connections, "
    f"{WRITE}:{GRPC} from {len(CALLERS[WRITE])} callers and {READ}:{GRPC} from {len(CALLERS[READ])}, "
    f"{len(SHADOWS)} processes with SpiceDB the authority and Keto the shadow, and the site reading, held"
)
