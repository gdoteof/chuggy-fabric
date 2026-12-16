#!/usr/bin/env python3
"""Refuse an AKS render where SpiceDB is not bounded as cluster/aks/spicedb/
declares it: who reaches each deployment, what each reaches, which secret each
pod holds, and what keeps the read-only deployment read-only.

    spicedb.py <repository root>

Every layer cluster/aks/flux/ declares is rendered as kustomize-controller
renders it (tests/aks-release-layer.py), chuggy's release included, since the
callers are its workloads.

WHO REACHES EACH SERVICE IS FOLDED OVER EVERY POLICY IN `spicedb` THAT SELECTS
ITS POD, as tests/keto.py folds Keto's: NetworkPolicies add up, so a second
policy opening a port leaves the first reading as it did. A peer in another
namespace is read as the rendered workloads it selects there, because that is
the question: a selector on a label two workloads carry admits both.
  - `spicedb:50051`, which writes, admits the API and the access plane in
    `chuggy`, and nothing else;
  - `spicedb-read:50051`, which only reads, the scheduler and the pool plane
    in `chuggy` and the site in `chug-gy`, and nothing else;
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

AND EACH SERVER as cluster/aks/spicedb/spicedb.yaml gives it: every command
names the postgres engine; one image, pinned by digest, in every pod, which
the layer's `force` reruns the migration on; the gateway, Watch, cluster
dispatch, telemetry and the release check off; JSON logs and metrics on 9090,
scraped by a ServiceMonitor; the four pods' pools at most 120 connections,
with no surge; pod security; memory requests, limits and a GOMEMLIMIT under
the limit that the caches, each sized outright, fit inside; no priority
class; two replicas each and a PodDisruptionBudget keeping one.

WHAT THIS CANNOT RESOLVE IT REFUSES: a peer that is an ipBlock, a whole
namespace or one named other than by `kubernetes.io/metadata.name`, an element
with no ports, a named port or `endPort`, and a policy whose podSelector uses
expressions.
"""

import importlib.util
import re
import sys
from pathlib import Path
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

# Who may reach each Service's gRPC port: (namespace, workload).
CALLERS = {
    WRITE: {("chuggy", "chuggy-api"), ("chuggy", "chuggy-access-plane")},
    READ: {("chuggy", "chuggy-scheduler"), ("chuggy", "chuggy-pool-plane"), ("chug-gy", "chug-gy")},
}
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


_spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")
release_layer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_layer)

# ------------------------------------------------------------- the render ----

flux = [d for d in release_layer.kustomize(ROOT / "cluster" / "aks" / "flux") if d]
layers = {d["metadata"]["name"]: d for d in flux if d.get("kind") == "Kustomization"}
documents = []
for layer in layers.values():
    try:
        documents += [d for d in release_layer.render(ROOT, layer) if d]
    except release_layer.Unrenderable as error:
        raise SystemExit(f"spicedb: {error}")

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
    """(namespace, selector labels) of a pod peer, or None, refused."""
    name = policy["metadata"]["name"]
    if set(entry) - {"namespaceSelector", "podSelector"} or "podSelector" not in entry:
        refuse(f"policy {name} admits a peer that is not a set of pods: {entry}")
        return None
    pods_ = entry["podSelector"]
    if set(pods_) - {"matchLabels"} or not pods_.get("matchLabels"):
        refuse(f"policy {name} admits pods by a selector this does not resolve: {pods_}")
        return None
    namespace = NAMESPACE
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

for failure in failures:
    print(failure, file=sys.stderr)
if failures:
    sys.exit(1)
print(
    f"spicedb: {len(pods)} workloads in {NAMESPACE}, {connections} connections, "
    f"{WRITE}:{GRPC} from {len(CALLERS[WRITE])} callers and {READ}:{GRPC} from {len(CALLERS[READ])}, held"
)
