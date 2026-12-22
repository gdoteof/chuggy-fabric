#!/usr/bin/env python3
"""Refuse an identity service that `serve` could reach the owner's database
URL from, that a pod but the door's and Traefik's could reach, that a route
serves more of than /v1/tenants, that is configured otherwise than the door and
Hydra are, or that runs other than as it is meant to; and an admin port in
`ory` that admits a caller not declared here; read off what `kubectl kustomize` renders of every AKS layer, its Secrets'
mapping among them, and never off the files.

    aks-identity.py <repository root>

THE LAYER. cluster/aks/flux/ declares the layer `identity`, which applies
./cluster/aks/identity from `fabric`, substitutes from `azure-settings`, and
waits on nothing: its pods wait on their Secrets and database by being
retried. Everything it renders is in the namespace `identity`, which enforces
`restricted`.

ONE DEPLOYMENT, TWO REPLICAS. Every pod workload any layer renders in
`identity` is the Deployment `identity`: two replicas, rolled with none
unavailable, spread over nodes by `kubernetes.io/hostname`, preferred and
not required; a PodDisruptionBudget in the namespace selects its pods and
keeps one. Its init containers are `migrate` alone, `migrate --config`, and
its containers `identity` alone, `serve --config`, of one configuration
file; each runs identity/server under ${REGISTRY_LOGIN_SERVER} by a commit's
tag and a digest, the same in both, and none replaces the entrypoint.

THE CONFIGURATION IS A GENERATED ConfigMap: the volume holding the file is a
ConfigMap the layer renders, named for its content, so an edit to it rolls
the pods. It listens on the port the container declares, and its
`databaseUrlFile` is the path at which each container finds its role's URL.

IT NAMES THE DOOR AND HYDRA AS THEY ARE. It has the keys `serve` takes and no
other. `audience` is the whole audience every rule of the door's for
identity.chug.gy puts in its token, `door.audience` the whole of the door's
`target_audience`, and `door.issuer` the issuer the door signs as.
`door.jwksUrl` and `hydra.adminUrl` are the Services `hydra-public` and
`hydra-admin` in `ory`, at the port each publishes, which lands on 4444 and
4445 of Hydra's pods; `hydra.tokenUrl` is /oauth2/token at Hydra's own issuer.
Run over broken copies too.

EACH CONTAINER SEES ITS OWN ROLE'S URL, AND `serve` NOTHING OF THE OWNER'S.
The file `databaseUrlFile` names resolves, through each container's mounts,
to a Secret volume's item: `identity-owner`'s `database-url` for `migrate`,
`identity-app`'s for `identity`. No container takes a Secret through its
environment, and `identity` mounts no volume that projects
`identity-owner`. Of the secrets layer's mapping into `identity`,
`identity-owner` composes its URL as `identity_owner` and `identity-app` as
`identity_app_login`, each from its own vault password alone.

THE POD HOLDS NO API TOKEN AND NOTHING IT NEED NOT. The pod and every
ServiceAccount in the namespace mount no token; every container runs with a
read-only root filesystem, no privilege escalation and every capability
dropped, and requests CPU and memory and limits memory. Startup and liveness
probe /healthz, readiness /readyz, on the configuration's port.

A CLUSTERIP SERVICE `identity` ON 8080, selecting the pods, and the
namespace's only Service.

ONE ROUTE, /v1/tenants AT identity.chug.gy. One Ingress in the namespace
serves that host at that path, by prefix, to the Service `identity`'s port
`http`, and nothing else: so /check, /healthz and /readyz, on the same port,
are on no route. No other kind of route is in the namespace, and no Ingress
in any layer serves the host elsewhere. That it asks the door first is
tests/aks-door.py's. Run over broken copies too, each of which it must refuse.

THE DOOR'S PODS AND TRAEFIK'S ALONE ARE ADMITTED. A policy in `identity`
selects every pod there for both ingress and egress, and the ingress rules
any layer renders in `identity` are two, each to TCP 8080 alone: from the
namespace `door`, pods labelled `app: door`, and from `kube-system`, pods
labelled `app.kubernetes.io/name: traefik`; run over broken copies too. That
those are the door's pods, and that the door reaches this Service's pods at
that port, is tests/aks-door.py's. Each egress rule names its ports and peers
and is one of three: 53 alone to kube-dns; TCP 5432 alone to address blocks that
except the cluster's pod and service ranges (infra/azure/aks.tf); or TCP 4444
and 4445 alone to the pods labelled `app: hydra` in `ory`. All three are there,
and no rule lets out 443 or anything else; run over broken copies too.

EACH ADMIN PORT IN `ory` ADMITS ITS DECLARED CALLERS. Hydra's 4445, Kratos's
4434 and Keto's 4467 authenticate nobody. Over every policy any layer renders
in `ory` that selects the server's pods, the peers admitted to its port from
outside `ory` are exactly CALLERS: a caller missing, one more, a whole
namespace or everyone is refused, and so is a port this cannot read as a
number. This service is Hydra's alone, by a rule that names 4445 and nothing
else, in a policy that selects Hydra's pods alone: a pod selected is closed to
what no policy admits. tests/ory-admin.py and tests/keto.py hold gtr's render,
which has not that policy. Run over broken copies too.

WHAT THIS CANNOT SEE: that the image's commit was built, that its program
reads its configuration as written, that the vault holds both passwords, and
what the CNI does with the policy, which only the cluster shows.
"""

import copy
import importlib.util
import ipaddress
import json
import posixpath
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import yaml

ROOT = Path(sys.argv[1]).resolve()
AKS = ROOT / "cluster" / "aks"
LAYER_NAME = "identity"
LAYER_PATH = "./cluster/aks/identity"
NAMESPACE = "identity"
DEPLOYMENT = "identity"
OWNER, APP = "identity-owner", "identity-app"
URL_KEY = "database-url"
PORT = 8080
IMAGE = re.compile(r"\$\{REGISTRY_LOGIN_SERVER\}/identity/server:[0-9a-f]{40}@sha256:[0-9a-f]{64}")
POD_KINDS = {"Pod", "Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "Job", "CronJob"}
KUBE_DNS = {
    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
    "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
}
THE_DOOR = {
    "from": [
        {
            "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "door"}},
            "podSelector": {"matchLabels": {"app": "door"}},
        }
    ],
    "ports": [{"protocol": "TCP", "port": PORT}],
}
TRAEFIK = {
    "from": [
        {
            "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
            "podSelector": {"matchLabels": {"app.kubernetes.io/name": "traefik"}},
        }
    ],
    "ports": [{"protocol": "TCP", "port": PORT}],
}


def pods(namespace, app):
    """The peer that is one namespace's pods labelled `app`."""
    return {
        "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": namespace}},
        "podSelector": {"matchLabels": {"app": app}},
    }


ORY = "ory"
HYDRA = pods(ORY, "hydra")
PUBLIC_PORT, ADMIN_PORT = 4444, 4445
IDENTITY, API, ACCESS_PLANE = pods(NAMESPACE, "identity"), pods("chuggy", "chuggy-api"), pods("chuggy", "chuggy-access-plane")
# Each admin port in `ory`: its server, its Service, the pods' port, and whom
# it admits from outside `ory`.
CALLERS = (
    ("hydra", "hydra-admin", ADMIN_PORT, [API, IDENTITY]),
    ("kratos", "kratos-admin", 4434, [ACCESS_PLANE]),
    ("keto", "keto-write", 4467, [API, ACCESS_PLANE]),
)
HOST = "identity.chug.gy"
ROUTE = (HOST, "/v1/tenants", "Prefix", {"service": {"name": "identity", "port": {"name": "http"}}})

failures = []


def refuse(message):
    failures.append(message)


def stop(message):
    failures.append(message)
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)


def show_refused(what, check, held, breakages):
    """Refuse a check that passes a broken copy of what it holds."""
    for breakage, change in breakages:
        copied = copy.deepcopy(held)
        change(copied)
        if not check(copied):
            refuse(f"{what}: the broken copy `{breakage}` is not refused")


def name(document):
    metadata = document.get("metadata") or {}
    return f"{document.get('kind')} {metadata.get('namespace')}/{metadata.get('name')}"


# --- the render -------------------------------------------------------------

_spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")
release_layer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_layer)
_spec = importlib.util.spec_from_file_location("ory_admin", ROOT / "tests" / "ory-admin.py")
ory_admin = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ory_admin)

flux = subprocess.run(
    ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(AKS / "flux")],
    capture_output=True,
    text=True,
)
if flux.returncode != 0:
    stop(f"cluster/aks/flux does not render: {flux.stderr.strip()}")
layers = {
    d["metadata"]["name"]: d for d in yaml.safe_load_all(flux.stdout) if d and d.get("kind") == "Kustomization"
}
everything = []
rendered = {}
for layer_name, layer in layers.items():
    try:
        rendered[layer_name] = release_layer.render(ROOT, layer)
    except release_layer.Unrenderable as error:
        stop(str(error))
    everything += rendered[layer_name]

# --- the layer --------------------------------------------------------------

layer = layers.get(LAYER_NAME)
if layer is None:
    stop(f"cluster/aks/flux declares no layer {LAYER_NAME}")
spec = layer.get("spec") or {}
if spec.get("path") != LAYER_PATH or spec.get("sourceRef") != release_layer.FABRIC:
    refuse(f"the layer {LAYER_NAME} applies {spec.get('sourceRef')} at {spec.get('path')}, not fabric at {LAYER_PATH}")
if (spec.get("postBuild") or {}).get("substituteFrom") != [{"kind": "ConfigMap", "name": "azure-settings"}]:
    refuse(f"the layer {LAYER_NAME} does not substitute from azure-settings alone")
if spec.get("dependsOn"):
    refuse(f"the layer {LAYER_NAME} waits on {spec['dependsOn']}; its pods wait on what they read by being retried")

documents = rendered[LAYER_NAME]
for document in documents:
    if document.get("kind") == "Namespace":
        if document["metadata"]["name"] != NAMESPACE:
            refuse(f"the layer makes the namespace {document['metadata']['name']}, not {NAMESPACE} alone")
    elif (document.get("metadata") or {}).get("namespace") != NAMESPACE:
        refuse(f"the layer renders {name(document)}, outside {NAMESPACE}")
namespaces = [d for d in documents if d.get("kind") == "Namespace"]
if len(namespaces) != 1:
    stop(f"the layer renders {len(namespaces)} namespaces, not {NAMESPACE}")
enforces = (namespaces[0]["metadata"].get("labels") or {}).get("pod-security.kubernetes.io/enforce")
if enforces != "restricted":
    refuse(f"{NAMESPACE} enforces {enforces!r}, not the restricted pod security standard")

in_namespace = [d for d in everything if (d.get("metadata") or {}).get("namespace") == NAMESPACE]


def of(kind):
    return [d for d in in_namespace if d.get("kind") == kind]


# --- the Deployment ---------------------------------------------------------

workloads = sorted(name(d) for d in in_namespace if d.get("kind") in POD_KINDS)
if workloads != [f"Deployment {NAMESPACE}/{DEPLOYMENT}"]:
    stop(f"{NAMESPACE} runs {workloads}, not the Deployment {DEPLOYMENT} alone")
(deployment,) = of("Deployment")
spec = deployment["spec"]
template = spec["template"]
pod = template["spec"]
labels = template["metadata"].get("labels") or {}
inits, containers = pod.get("initContainers") or [], pod.get("containers") or []
everyone = inits + containers

if spec.get("replicas") != 2:
    refuse(f"{DEPLOYMENT} runs {spec.get('replicas')} replicas, not two")
strategy = spec.get("strategy") or {}
if strategy.get("type", "RollingUpdate") != "RollingUpdate" or (strategy.get("rollingUpdate") or {}).get(
    "maxUnavailable"
) not in (0, "0%"):
    refuse(f"{DEPLOYMENT} rolls by {strategy}, not with none unavailable")
spread = [
    c
    for c in pod.get("topologySpreadConstraints") or []
    if c.get("topologyKey") == "kubernetes.io/hostname"
    and c.get("whenUnsatisfiable") == "ScheduleAnyway"
    and ((c.get("labelSelector") or {}).get("matchLabels") or {}).items() <= labels.items()
    and (c.get("labelSelector") or {}).get("matchLabels")
]
if not spread:
    refuse(f"{DEPLOYMENT}'s pods are not spread over nodes where they can be")
budgets = [
    b
    for b in of("PodDisruptionBudget")
    if ((b["spec"].get("selector") or {}).get("matchLabels") or {}).items() <= labels.items()
    and (b["spec"].get("selector") or {}).get("matchLabels")
]
if [b["spec"].get("minAvailable") for b in budgets] != [1]:
    refuse(f"{DEPLOYMENT}'s pods are kept by {[name(b) for b in budgets]}, not one budget keeping one")

config_paths = set()
for container, verb in [(c, "migrate") for c in inits] + [(c, "serve") for c in containers]:
    args = container.get("args") or []
    if len(args) != 3 or args[:2] != [verb, "--config"]:
        refuse(f"container {container['name']} runs {args}, not {verb} --config <file>")
    else:
        config_paths.add(args[2])
if [c["name"] for c in inits] != ["migrate"]:
    refuse(f"{DEPLOYMENT}'s init containers are {[c['name'] for c in inits]}, not migrate alone")
if [c["name"] for c in containers] != [DEPLOYMENT]:
    refuse(f"{DEPLOYMENT}'s containers are {[c['name'] for c in containers]}, not {DEPLOYMENT} alone")
if len(config_paths) != 1:
    stop(f"{DEPLOYMENT}'s containers read the configurations {sorted(config_paths)}, not one")
(CONFIG,) = config_paths
images = {c.get("image") for c in everyone}
if len(images) != 1 or not all(IMAGE.fullmatch(str(i)) for i in images):
    refuse(f"{DEPLOYMENT} runs {sorted(map(str, images))}, not one identity/server by tag and digest")
for container in everyone:
    if "command" in container:
        refuse(f"container {container['name']} replaces the image's entrypoint")

# --- where each container reads a file from ---------------------------------

volumes = {v["name"]: v for v in pod.get("volumes") or []}
configmaps = {d["metadata"]["name"]: d for d in of("ConfigMap")}


def source(container, path):
    """The volume and the item within it a container reads `path` from, by its
    deepest mount: (volume, relative path)."""
    best = None
    for mount in container.get("volumeMounts") or []:
        root = mount["mountPath"].rstrip("/")
        if path == root or path.startswith(root + "/"):
            if best is None or len(root) > len(best[0]):
                best = (root, mount)
    if best is None:
        return None, None
    root, mount = best
    relative = posixpath.relpath(path, root)
    if mount.get("subPath"):
        relative = posixpath.normpath(posixpath.join(mount["subPath"], relative))
    return volumes.get(mount["name"]), relative


def secret_item(volume, relative):
    """(Secret, key) a Secret volume serves at `relative`."""
    secret = (volume or {}).get("secret")
    if not secret:
        return None
    for item in secret.get("items") or []:
        if item.get("path") == relative:
            return secret.get("secretName"), item.get("key")
    if not secret.get("items"):
        return secret.get("secretName"), relative
    return None


def projected_secrets(volume):
    found = set()
    if (volume.get("secret") or {}).get("secretName"):
        found.add(volume["secret"]["secretName"])
    for projection in (volume.get("projected") or {}).get("sources") or []:
        if (projection.get("secret") or {}).get("name"):
            found.add(projection["secret"]["name"])
    return found


# --- the configuration ------------------------------------------------------

configuration = None
config_texts = set()
for container in everyone:
    volume, relative = source(container, CONFIG)
    held = ((volume or {}).get("configMap") or {}).get("name")
    if held not in configmaps or not re.fullmatch(r".+-[a-z0-9]{10}", held or ""):
        refuse(f"container {container['name']} reads {CONFIG} from {volume}, not a ConfigMap generated from its content")
        continue
    text = (configmaps[held].get("data") or {}).get(relative)
    if text is None:
        refuse(f"ConfigMap {held} holds no {relative}, which container {container['name']} reads as {CONFIG}")
        continue
    config_texts.add(text)
if len(config_texts) != 1:
    stop(f"{DEPLOYMENT}'s containers read {len(config_texts)} configurations, not one")
configuration = json.loads(next(iter(config_texts)))
listen = configuration.get("listen") or {}
URL_FILE = configuration.get("databaseUrlFile")
if listen.get("port") != PORT:
    refuse(f"the configuration listens on {listen.get('port')}, not {PORT}")
if not isinstance(URL_FILE, str) or not URL_FILE.startswith("/"):
    stop(f"the configuration's databaseUrlFile is {URL_FILE!r}, not a path")

# --- the configuration against the door's and Hydra's ------------------------

CONFIGURED = {
    "listen": {"host", "port"},
    "databaseUrlFile": None,
    "audience": None,
    "door": {"issuer", "jwksUrl", "audience"},
    "hydra": {"adminUrl", "tokenUrl"},
}


def only(documents, namespace, key):
    """The text of the one ConfigMap in `namespace` holding `key`."""
    found = [
        d["data"][key]
        for d in documents
        if d["kind"] == "ConfigMap" and d["metadata"].get("namespace") == namespace and key in (d.get("data") or {})
    ]
    if len(found) != 1:
        stop(f"{len(found)} ConfigMaps in {namespace} hold {key}, not one")
    return found[0]


def hydra_url(documents, url, service, pod_port, path):
    """What is wrong with an address that is to be `path` at one of Hydra's
    Services; None where nothing is."""
    server = ory_admin.one(documents, "Deployment", "hydra", ORY)
    published, target = ory_admin.resolved_port(ory_admin.one(documents, "Service", service, ORY), server)
    if url != f"http://{service}.{ORY}.svc.cluster.local:{published}{path}":
        return f"{url} is not {path or 'the root'} at the Service {service} in {ORY}, on {published}"
    if target != pod_port:
        return f"{url} lands on {target} of Hydra's pods, not {pod_port}"
    return None


def misconfigured(held):
    """What is wrong with (configuration, documents), where the configuration
    is to name the door and Hydra as the documents render them."""
    configured, documents = held
    out = []
    keys = {k: set(v) if isinstance(v, dict) else None for k, v in configured.items()}
    if keys != CONFIGURED:
        return [f"the configuration has the keys {keys}, not {CONFIGURED}"]
    door = yaml.safe_load(only(documents, "door", "config.yaml"))
    issued = [
        r for r in json.loads(only(documents, "door", "rules.json"))
        if urlsplit(r["match"]["url"].replace("http<s?>", "https")).hostname == HOST
    ]
    if not issued:
        out.append(f"the door has no rule for {HOST}")
    for rule in issued:
        for mutator in rule["mutators"]:
            claims = re.match(r'\{"aud":(\[[^\]]*\]),', (mutator.get("config") or {}).get("claims", ""))
            carried = json.loads(claims.group(1)) if claims else None
            if carried != [configured["audience"]]:
                out.append(f"audience is {configured['audience']}, and the door's rule {rule['id']} puts {carried} in its token")
    asked = door["authenticators"]["jwt"]["config"]["target_audience"]
    if asked != [configured["door"]["audience"]]:
        out.append(f"door.audience is {configured['door']['audience']}, and the door asks {asked} of an access token")
    signer = door["mutators"]["id_token"]["config"]["issuer_url"]
    if configured["door"]["issuer"] != signer:
        out.append(f"door.issuer is {configured['door']['issuer']}, and the door signs as {signer}")
    try:
        for url, service, port, path in (
            (configured["door"]["jwksUrl"], "hydra-public", PUBLIC_PORT, "/.well-known/jwks.json"),
            (configured["hydra"]["adminUrl"], "hydra-admin", ADMIN_PORT, ""),
        ):
            wrong = hydra_url(documents, url, service, port, path)
            if wrong:
                out.append(wrong)
        server = ory_admin.container(ory_admin.one(documents, "Deployment", "hydra", ORY), "hydra")
        issuer = [e.get("value") for e in server["env"] if e["name"] == "URLS_SELF_ISSUER"]
        if [configured["hydra"]["tokenUrl"]] != [f"{i}/oauth2/token" for i in issuer]:
            out.append(f"hydra.tokenUrl is {configured['hydra']['tokenUrl']}, and Hydra's issuer is {issuer}")
    except SystemExit as error:
        out.append(str(error))
    return out


NEIGHBOURS = [d for d in everything if (d.get("metadata") or {}).get("namespace") in (ORY, "door")]


def configure(section, key, value):
    return lambda held: (held[0][section] if section else held[0]).update({key: value})


found = misconfigured((configuration, NEIGHBOURS))
failures += found
if not found:
    show_refused("the configuration", misconfigured, (configuration, NEIGHBOURS), (
        ("no audience", lambda held: held[0].pop("audience")),
        ("a key `serve` does not take", configure("hydra", "publicUrl", "https://auth.chug.gy")),
        ("another product's audience", configure(None, "audience", "https://next.chug.gy")),
        ("the audience with a slash", configure(None, "audience", "https://identity.chug.gy/")),
        ("another door audience", configure("door", "audience", "https://identity.chug.gy")),
        ("another issuer", configure("door", "issuer", "https://auth.vteng.io")),
        ("the keys at the admin port", configure("door", "jwksUrl", "http://hydra-admin.ory.svc.cluster.local:4445/.well-known/jwks.json")),
        ("the public port as the admin's", configure("hydra", "adminUrl", "http://hydra-public.ory.svc.cluster.local:4444")),
        ("Kratos's admin port", configure("hydra", "adminUrl", "http://kratos-admin.ory.svc.cluster.local:4434")),
        ("tokens at gtr's Hydra", configure("hydra", "tokenUrl", "https://auth.vteng.io/oauth2/token")),
        ("the admin Service on Hydra's public port", lambda held: ory_admin.one(held[1], "Service", "hydra-admin", ORY)["spec"]["ports"][0].update(targetPort="public")),
    ))

# --- each container's database URL ------------------------------------------

for container, wanted in [(c, OWNER) for c in inits] + [(c, APP) for c in containers]:
    volume, relative = source(container, URL_FILE)
    got = secret_item(volume, relative) if volume else None
    if got != (wanted, URL_KEY):
        refuse(f"container {container['name']} reads {URL_FILE} from {got}, not {wanted}'s {URL_KEY}")
    if any("valueFrom" in e for e in container.get("env") or []) or container.get("envFrom"):
        refuse(f"container {container['name']} takes its environment from elsewhere: its URL is its file alone")
for container in containers:
    for mount in container.get("volumeMounts") or []:
        if OWNER in projected_secrets(volumes.get(mount["name"]) or {}):
            refuse(f"container {container['name']} mounts {mount['name']}, which holds {OWNER}: serve sees the owner's URL")

# Of the mapping into `identity`, each Secret's URL signs in as its own role,
# from its own password.
mapped = {}
for document in everything:
    if document.get("kind") != "ClusterExternalSecret":
        continue
    selectors = document["spec"].get("namespaceSelectors") or []
    if {"matchLabels": {"kubernetes.io/metadata.name": NAMESPACE}} not in selectors:
        continue
    external = document["spec"].get("externalSecretSpec") or {}
    target = (external.get("target") or {}).get("name") or document["spec"].get("externalSecretName")
    mapped[target] = external
for secret, role, vault in ((OWNER, "identity_owner", "identity-owner-password"), (APP, "identity_app_login", "identity-app-password")):
    external = mapped.get(secret)
    if external is None:
        refuse(f"nothing maps the Secret {secret} into {NAMESPACE}")
        continue
    data = [((e.get("remoteRef") or {}).get("key"), e.get("secretKey")) for e in external.get("data") or []]
    if data != [(vault, "password")]:
        refuse(f"{secret} in {NAMESPACE} maps {data}, not {vault} alone")
    url = ((external.get("target") or {}).get("template") or {}).get("data", {}).get(URL_KEY, "")
    if not re.fullmatch(rf"postgres://{role}:\{{\{{ index \. \"password\" \}}\}}@\$\{{POSTGRES_HOST\}}:5432/identity\?sslmode=(require|verify-full)", url):
        refuse(f"{secret}'s {URL_KEY} is {url!r}, not {role}'s on the database identity over TLS")

# --- what the pod holds -----------------------------------------------------

if pod.get("automountServiceAccountToken") is not False:
    refuse(f"{DEPLOYMENT}'s pod mounts an API token")
for account in of("ServiceAccount"):
    if account.get("automountServiceAccountToken") is not False:
        refuse(f"{name(account)} mounts an API token")
for container in everyone:
    context = container.get("securityContext") or {}
    if (
        context.get("readOnlyRootFilesystem") is not True
        or context.get("allowPrivilegeEscalation") is not False
        or (context.get("capabilities") or {}).get("drop") != ["ALL"]
        or (context.get("capabilities") or {}).get("add")
    ):
        refuse(f"container {container['name']} runs with {context}, not read-only, unescalated and without capabilities")
    resources = container.get("resources") or {}
    if not {"cpu", "memory"} <= set(resources.get("requests") or {}) or "memory" not in (resources.get("limits") or {}):
        refuse(f"container {container['name']} requests {resources}, not CPU and memory with a memory limit")

ports = {p.get("name"): p.get("containerPort") for c in containers for p in c.get("ports") or []}


def probe(container, kind):
    got = (container.get(kind) or {}).get("httpGet") or {}
    port = got.get("port")
    return got.get("path"), ports.get(port, port)


for container in containers:
    for kind, path in (("startupProbe", "/healthz"), ("livenessProbe", "/healthz"), ("readinessProbe", "/readyz")):
        if probe(container, kind) != (path, PORT):
            refuse(f"container {container['name']}'s {kind} asks {probe(container, kind)}, not {path} on {PORT}")

# --- the Service, and its one route -----------------------------------------

services = of("Service")
if [s["metadata"]["name"] for s in services] != [DEPLOYMENT]:
    refuse(f"{NAMESPACE}'s Services are {[s['metadata']['name'] for s in services]}, not {DEPLOYMENT} alone")
for service in services:
    sspec = service["spec"]
    selector = sspec.get("selector") or {}
    targets = {p.get("targetPort") for p in sspec.get("ports") or []}
    if (
        sspec.get("type", "ClusterIP") != "ClusterIP"
        or [p.get("port") for p in sspec.get("ports") or []] != [PORT]
        or not selector
        or not selector.items() <= labels.items()
        or not all(ports.get(t, t) == PORT for t in targets)
    ):
        refuse(f"{name(service)} is not a ClusterIP Service on {PORT} to {DEPLOYMENT}'s pods")
for route in in_namespace:
    if route.get("kind") in ("IngressRoute", "IngressRouteTCP", "HTTPRoute"):
        refuse(f"{name(route)} routes into {NAMESPACE}")


def misrouted(ingresses):
    """What the Ingresses in the namespace, and those anywhere naming HOST,
    serve, where it is not ROUTE alone; None where it is."""
    served = []
    for ingress in ingresses:
        ispec = ingress["spec"]
        rules = ispec.get("rules") or []
        if ingress["metadata"].get("namespace") != NAMESPACE and not any(r.get("host") == HOST for r in rules):
            continue
        if "defaultBackend" in ispec:
            served.append((None, None, None, ispec["defaultBackend"]))
        for rule in rules:
            for path in (rule.get("http") or {}).get("paths") or [{}]:
                served.append((rule.get("host"), path.get("path"), path.get("pathType"), path.get("backend")))
    return None if served == [ROUTE] else served


def own(ingresses):
    return next(i for i in ingresses if i["metadata"].get("namespace") == NAMESPACE)


def paths(ingresses):
    return own(ingresses)["spec"]["rules"][0]["http"]["paths"]


INGRESSES = [d for d in everything if d.get("kind") == "Ingress"]
served = misrouted(INGRESSES)
if served is not None:
    refuse(f"the Ingresses of {NAMESPACE} and {HOST} serve {served}, not {ROUTE} alone")
else:
    for breakage, change in (
        ("no Ingress", lambda i: i.remove(own(i))),
        ("the whole host", lambda i: paths(i)[0].update(path="/")),
        ("/check beside it", lambda i: paths(i).append(dict(paths(i)[0], path="/check"))),
        ("a second host", lambda i: own(i)["spec"]["rules"].append(dict(own(i)["spec"]["rules"][0], host="other.chug.gy"))),
        ("every other host, by a default backend", lambda i: own(i)["spec"].update(defaultBackend=ROUTE[3])),
        ("another Service", lambda i: paths(i)[0]["backend"]["service"].update(name="other")),
        ("the host in another namespace too", lambda i: i.append(
            dict(copy.deepcopy(own(i)), metadata={"name": "other", "namespace": "chuggy"}))),
    ):
        copied = copy.deepcopy(INGRESSES)
        change(copied)
        if misrouted(copied) is None:
            refuse(f"the route: the broken copy `{breakage}` is not refused")

# --- the door's pods and Traefik's in; DNS, Postgres and Hydra out -----------

aks_tf = (ROOT / "infra" / "azure" / "aks.tf").read_text()
CLUSTER = [
    ipaddress.ip_network(re.search(rf'{field}\s*=\s*"([^"]+)"', aks_tf).group(1))
    for field in ("pod_cidr", "service_cidr")
]
policies = of("NetworkPolicy")
if not any(
    p["spec"].get("podSelector") == {} and {"Ingress", "Egress"} <= set(p["spec"].get("policyTypes") or [])
    for p in policies
):
    refuse(f"no NetworkPolicy in {NAMESPACE} isolates every pod there for ingress and egress")


def kind_of(rule):
    ports, peers = rule.get("ports") or [], rule.get("to") or []
    if not ports or not peers or any("endPort" in p for p in ports):
        return None
    pairs = {(p.get("protocol", "TCP"), p.get("port")) for p in ports}
    if pairs <= {("UDP", 53), ("TCP", 53)} and all(peer == KUBE_DNS for peer in peers):
        return "dns"
    if pairs == {("TCP", 5432)} and all(set(peer) == {"ipBlock"} for peer in peers):
        for peer in peers:
            block = peer["ipBlock"]
            inside = ipaddress.ip_network(block["cidr"])
            excepted = [ipaddress.ip_network(e) for e in block.get("except") or []]
            for network in CLUSTER:
                if network.overlaps(inside) and not any(network.subnet_of(e) for e in excepted):
                    return None
        return "postgres"
    if pairs == {("TCP", PUBLIC_PORT), ("TCP", ADMIN_PORT)} and all(peer == HYDRA for peer in peers):
        return "hydra"
    return None


def mislet(policies):
    """What is wrong with where the policies let the pods go."""
    out, kinds = [], set()
    for policy in policies:
        for rule in policy["spec"].get("egress") or []:
            kind = kind_of(rule)
            if kind is None:
                out.append(
                    f"{name(policy)} lets out {rule}, which is neither 53 to kube-dns, 5432 outside the cluster, "
                    f"nor {PUBLIC_PORT} and {ADMIN_PORT} to Hydra's pods"
                )
            kinds.add(kind)
    missing = {"dns", "postgres", "hydra"} - kinds
    if missing:
        out.append(f"{NAMESPACE}'s policies do not let out {sorted(missing)}")
    return out


def misadmitted(policies):
    """What is wrong with whom the policies admit."""
    out, rules = [], [(p, r) for p in policies for r in p["spec"].get("ingress") or []]
    for policy, rule in rules:
        if rule not in (THE_DOOR, TRAEFIK):
            out.append(f"{name(policy)} admits {rule}, neither the door's pods nor Traefik's to {PORT} alone")
    for who, wanted in (("the door's", THE_DOOR), ("Traefik's", TRAEFIK)):
        if not any(rule == wanted for _, rule in rules):
            out.append(f"no policy in {NAMESPACE} admits {who} pods to {PORT} alone")
    return out


def admitting(policies):
    return next(p["spec"]["ingress"] for p in policies if p["spec"].get("ingress"))


found = misadmitted(policies)
failures += found
if not found:
    for breakage, change in (
        ("Traefik not admitted", lambda p: admitting(p).remove(TRAEFIK)),
        ("the door not admitted", lambda p: admitting(p).remove(THE_DOOR)),
        ("Traefik on every port", lambda p: admitting(p)[admitting(p).index(TRAEFIK)].pop("ports")),
        ("all of kube-system", lambda p: admitting(p)[admitting(p).index(TRAEFIK)]["from"][0].pop("podSelector")),
        ("Traefik's label in any namespace", lambda p: admitting(p)[admitting(p).index(TRAEFIK)]["from"][0].update(namespaceSelector={})),
        ("everyone", lambda p: admitting(p).append({})),
    ):
        copied = copy.deepcopy(policies)
        change(copied)
        if not misadmitted(copied):
            refuse(f"who is admitted: the broken copy `{breakage}` is not refused")



def to_hydra(policies):
    return next(r for p in policies for r in p["spec"].get("egress") or [] if HYDRA in (r.get("to") or []))


found = mislet(policies)
failures += found
if not found:
    show_refused("where it reaches", mislet, policies, (
        ("Hydra not reached", lambda p: next(q for q in p if q["spec"].get("egress"))["spec"]["egress"].remove(to_hydra(p))),
        ("all of `ory`", lambda p: to_hydra(p)["to"][0].pop("podSelector")),
        ("every pod of `ory`, by an empty selector", lambda p: to_hydra(p)["to"][0].update(podSelector={})),
        ("Hydra's label in any namespace", lambda p: to_hydra(p)["to"][0].update(namespaceSelector={})),
        ("Kratos beside Hydra", lambda p: to_hydra(p)["to"].append(pods(ORY, "kratos"))),
        ("Kratos's admin port", lambda p: to_hydra(p)["ports"].append({"protocol": "TCP", "port": 4434})),
        ("Hydra on every port", lambda p: to_hydra(p).pop("ports")),
        ("Hydra by the pods' addresses", lambda p: to_hydra(p).update(to=[{"ipBlock": {"cidr": str(CLUSTER[0])}}])),
        ("HTTPS anywhere", lambda p: p[0]["spec"]["egress"].append(
            {"to": [{"ipBlock": {"cidr": "0.0.0.0/0"}}], "ports": [{"protocol": "TCP", "port": 443}]})),
    ))

# --- whom `ory`'s admin ports admit --------------------------------------------


def takes(rule, port):
    """Whether an ingress rule admits to `port`; a port it names by anything
    but a number is taken for it."""
    entries = rule.get("ports") or [{}]
    return any(
        entry.get("protocol", "TCP") == "TCP"
        and (not isinstance(entry.get("port"), int) or entry["port"] <= port <= entry.get("endPort", entry["port"]))
        for entry in entries
    )


def misopened(documents):
    """What is wrong with whom `ory`'s policies admit to its admin ports."""
    out = []
    admitting = [
        p for p in documents
        if p["kind"] == "NetworkPolicy" and p["metadata"]["namespace"] == ORY
        and "Ingress" in (p["spec"].get("policyTypes") or ["Ingress"])
    ]
    try:
        for server, service, port, callers in CALLERS:
            deployment = ory_admin.one(documents, "Deployment", server, ORY)
            _, target = ory_admin.resolved_port(ory_admin.one(documents, "Service", service, ORY), deployment)
            if target != port:
                out.append(f"{service} lands on {target}, not {port}")
            selecting = [
                p for p in admitting
                if ory_admin.selects(p["spec"].get("podSelector") or {}, ory_admin.pod_labels(deployment), name(p))
            ]
            if not selecting:
                out.append(f"no policy in {ORY} isolates {server}'s pods, so {port} is open to every pod")
            found = []
            for policy in selecting:
                for rule in policy["spec"].get("ingress") or []:
                    if not takes(rule, port):
                        continue
                    for peer in rule.get("from") or ["everyone"]:
                        # A bare podSelector is `ory`'s own pods.
                        if peer == "everyone" or set(peer) != {"podSelector"}:
                            found.append(peer)
                            if peer not in callers:
                                out.append(f"{name(policy)} admits {peer} to {service}, {port}, which is no declared caller of it")
            out += [f"{service}, {port}, does not admit its caller {caller}" for caller in callers if caller not in found]
        selector = {"matchLabels": ory_admin.one(documents, "Service", "hydra-admin", ORY)["spec"]["selector"]}
    except SystemExit as error:
        return out + [str(error)]
    for policy in admitting:
        for rule in policy["spec"].get("ingress") or []:
            if IDENTITY not in (rule.get("from") or []):
                continue
            if rule != {"from": [IDENTITY], "ports": [{"protocol": "TCP", "port": ADMIN_PORT}]}:
                out.append(f"{name(policy)} admits {NAMESPACE}'s pods by {rule}, not them alone to {ADMIN_PORT} alone")
            if policy["spec"].get("podSelector") != selector:
                out.append(f"{name(policy)} selects {policy['spec'].get('podSelector')}, not Hydra's pods alone")
    return out


def opening(documents):
    """The policy that admits this service to Hydra's admin port."""
    return next(
        d for d in documents
        if d["kind"] == "NetworkPolicy" and any(IDENTITY in (r.get("from") or []) for r in d["spec"].get("ingress") or [])
    )


def rule_of(documents):
    return opening(documents)["spec"]["ingress"][0]


def also(app, port, peer=IDENTITY):
    """One more policy, admitting `peer` to one server's port."""
    return lambda documents: documents.append({
        "kind": "NetworkPolicy",
        "metadata": {"name": "another", "namespace": ORY},
        "spec": {
            "podSelector": {"matchLabels": {"app": app}},
            "policyTypes": ["Ingress"],
            "ingress": [{"from": [peer], "ports": [{"protocol": "TCP", "port": port}]}],
        },
    })


if not IDENTITY["podSelector"]["matchLabels"].items() <= labels.items():
    refuse(f"Hydra's admin port admits {IDENTITY}, which are not {DEPLOYMENT}'s pods, labelled {labels}")
found = misopened(NEIGHBOURS)
failures += found
if not found:
    show_refused("`ory`'s admin ports", misopened, NEIGHBOURS, (
        ("this service not admitted", lambda d: d.remove(opening(d))),
        ("this service on Kratos's admin port, by a policy", also("kratos", 4434)),
        ("this service on Kratos's admin port, in its rule", lambda d: rule_of(d)["ports"].append({"protocol": "TCP", "port": 4434})),
        ("this service on Keto's write port", also("keto", 4467)),
        ("all of its namespace", lambda d: rule_of(d)["from"][0].pop("podSelector")),
        ("all of its namespace, by an empty selector", lambda d: rule_of(d)["from"][0].update(podSelector={})),
        ("its label in any namespace", lambda d: rule_of(d)["from"][0].update(namespaceSelector={})),
        ("a third namespace, in its rule", lambda d: rule_of(d)["from"].append(pods("chug", "chug"))),
        ("a third namespace, by a policy", also("hydra", ADMIN_PORT, pods("chug", "chug"))),
        ("a third namespace, by the port's name", also("hydra", "admin", pods("chug", "chug"))),
        ("everyone", lambda d: rule_of(d).pop("from")),
        ("every port", lambda d: rule_of(d).pop("ports")),
        ("every pod of `ory` selected", lambda d: opening(d)["spec"].update(podSelector={})),
    ))

if failures:
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
print(f"AKS identity: {DEPLOYMENT}, two replicas, migrate as the owner and serve as the app, the door's pods and Traefik's alone in, {ROUTE[1]} at {HOST} alone routed, configured as the door and Hydra are, Hydra's admin port its callers' alone, held")
