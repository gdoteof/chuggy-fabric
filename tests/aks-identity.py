#!/usr/bin/env python3
"""Refuse an identity service that `serve` could reach the owner's database
URL from, that a pod but the door's, Traefik's and the orchestrator's could
reach, that a route serves more of than /v1/tenants, /v1/invitations and /console, whose
relay's token anything but `serve` could read, that opens its stream of
events to a token meant for something else, that is configured otherwise than the door,
Hydra and Kratos are, or that runs other than as it is meant to; and an admin port in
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

IT NAMES THE DOOR, HYDRA AND KRATOS AS THEY ARE. It has the keys `serve` takes and no
other. `audience` is the whole audience every rule of the door's for
identity.chug.gy puts in its token, `door.audience` the whole of the door's
`target_audience`, and `door.issuer` the issuer the door signs as.
`door.jwksUrl` and `hydra.adminUrl` are the Services `hydra-public` and
`hydra-admin` in `ory`, at the port each publishes, which lands on 4444 and
4445 of Hydra's pods; `hydra.tokenUrl` is /oauth2/token at Hydra's own issuer.
`kratos.adminUrl` is the Service `kratos-admin` there likewise, on 4434 of
Kratos's pods.
`invitations` is INVITATIONS whole: the relay, who the mail is from and the page
its link is to. Run over broken copies too.

ONE TOKEN OPENS THE STREAM, /v1/events. `events` is EVENTS whole: its issuer
and `jwksUrl` are `door`'s too, so Hydra signs it; its audience is not the
API's, nor the one the door asks for, nor one any rule of the door's, for any
host, puts in a token; and its subject is the id of no client any layer
declares or is configured as, but one declared to Hydra for that audience
alone. Run over broken copies too.

EACH CONTAINER SEES ITS OWN ROLE'S URL, AND `serve` NOTHING OF THE OWNER'S.
The file `databaseUrlFile` names resolves, through each container's mounts,
to a Secret volume's item: `identity-owner`'s `database-url` for `migrate`,
`identity-app`'s for `identity`. No container takes a Secret through its
environment, and `identity` mounts no volume that projects
`identity-owner`. Of the secrets layer's mapping into `identity`,
`identity-owner` composes its URL as `identity_owner` and `identity-app` as
`identity_app_login`, each from its own vault password alone.

`serve` ALONE HOLDS THE RELAY'S TOKEN. The file `invitations.relay.passwordFile`
names resolves, through the mounts of `identity`, to `kratos-courier`'s
`smtp-token`, which the secrets layer maps into `identity` from the vault's
`kratos-courier-smtp-token` and from nothing else. The Secrets `identity` mounts
are that one and `identity-app`, and `migrate` mounts `identity-owner` alone.
Run over broken copies too.

THE POD HOLDS NO API TOKEN AND NOTHING IT NEED NOT. The pod and every
ServiceAccount in the namespace mount no token; every container runs with a
read-only root filesystem, no privilege escalation and every capability
dropped, and requests CPU and memory and limits memory. Startup and liveness
probe /healthz, readiness /readyz, on the configuration's port.

A CLUSTERIP SERVICE `identity` ON 8080, selecting the pods, and the
namespace's only Service.

THREE PATHS, /v1/tenants, /v1/invitations AND /console, AT identity.chug.gy.
The Ingress `identity` serves that host at the first two and the Ingress
`identity-console` at the last alone, by prefix, to the Service
`identity`'s port `http`, and nothing else: so /v1/events, /check, /healthz and /readyz, on the
same port, are on no route. No other kind of route is in the namespace, and
in no layer does an Ingress serve the host elsewhere, or a route of any kind
name this Service or an ExternalName that is it. That it asks the door first is
tests/aks-door.py's. Run over broken copies too, each of which it must refuse.

THE DOOR'S PODS, TRAEFIK'S AND THE ORCHESTRATOR'S ALONE ARE ADMITTED. A policy in `identity`
selects every pod there for both ingress and egress, and the ingress rules
any layer renders in `identity` are three, each to TCP 8080 alone: from the
namespace `door`, pods labelled `app: door`; from `kube-system`, pods
labelled `app.kubernetes.io/name: traefik`; and from `chug`, pods labelled
`app: chug-api` or `app: chug-effects`, which of every workload any layer
renders are those two Deployments' and no other's; run over broken copies
too. That the first are the door's pods, and that the door reaches this Service's pods at
that port, is tests/aks-door.py's. Each egress rule names its ports and peers
and is one of five: 53 alone to kube-dns; TCP 5432 alone, or 465 alone, to
address blocks that except the cluster's pod and service ranges
(infra/azure/aks.tf); TCP 4444
and 4445 alone to the pods labelled `app: hydra` in `ory`; or TCP 4434 alone to
those labelled `app: kratos` there. All five are there,
and no rule lets out 443 or anything else; run over broken copies too.

EACH ADMIN PORT IN `ory` ADMITS ITS DECLARED CALLERS. Hydra's 4445, Kratos's
4434 and Keto's 4467 authenticate nobody. Over every policy any layer renders
in `ory` that selects the server's pods, the peers admitted to its port from
outside `ory` are exactly CALLERS: a caller missing, one more, a whole
namespace or everyone is refused, and so is a port this cannot read as a
number. This service is Hydra's and Kratos's, each by a rule that names that
server's admin port and nothing else, in a policy that selects that server's
pods alone: a pod selected is closed to what no policy admits. On Kratos's,
the access plane is the one other caller from outside `ory`. tests/ory-admin.py and tests/keto.py hold gtr's render,
which has not those policies. Run over broken copies too.

WHAT THIS CANNOT SEE: that the image's commit was built, that its program
reads its configuration as written, that Hydra holds no client `chug-events`
made by hand for another use, what leaves `chug`, that the vault holds both
passwords and the token, that the relay takes it and delivers, and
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
RELAY, TOKEN_KEY, TOKEN_VAULT = "kratos-courier", "smtp-token", "kratos-courier-smtp-token"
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
# The one token that opens /v1/events.
EVENTS = {
    "issuer": "https://auth.chug.gy",
    "audience": "https://identity.chug.gy/events",
    "jwksUrl": "http://hydra-public.ory.svc.cluster.local:4444/.well-known/jwks.json",
    "subject": "chug-events",
}
# What invitations are mailed through, whom from, and the page their link is to.
INVITATIONS = {
    "relay": {
        "host": "smtp.mx.cloudflare.net",
        "port": 465,
        "user": "api_token",
        "passwordFile": "/var/run/identity/relay/password",
    },
    "sender": {"address": "no-reply@mail.chug.gy", "name": "chuggy"},
    "link": "https://chug.chug.gy/invitations/",
}


def pods(namespace, app):
    """The peer that is one namespace's pods labelled `app`."""
    return {
        "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": namespace}},
        "podSelector": {"matchLabels": {"app": app}},
    }


# The orchestrator's processes, which read the stream.
CHUG = "chug"
READERS = ["chug-api", "chug-effects"]
THE_ORCHESTRATOR = {
    "from": [pods(CHUG, app) for app in READERS],
    "ports": [{"protocol": "TCP", "port": PORT}],
}
ORY = "ory"
HYDRA, KRATOS = pods(ORY, "hydra"), pods(ORY, "kratos")
PUBLIC_PORT, ADMIN_PORT, KRATOS_ADMIN_PORT = 4444, 4445, 4434
IDENTITY, API, ACCESS_PLANE = pods(NAMESPACE, "identity"), pods("chuggy", "chuggy-api"), pods("chuggy", "chuggy-access-plane")
# Each admin port in `ory`: its server, its Service, the pods' port, and whom
# it admits from outside `ory`.
CALLERS = (
    ("hydra", "hydra-admin", ADMIN_PORT, [API, IDENTITY]),
    ("kratos", "kratos-admin", KRATOS_ADMIN_PORT, [ACCESS_PLANE, IDENTITY]),
    ("keto", "keto-write", 4467, [API, ACCESS_PLANE]),
)
HOST = "identity.chug.gy"
EVENTS_PATH = "/v1/events"
# What Traefik takes a route from beside an Ingress, by its own kinds and the
# Gateway API's.
ROUTES = {
    "IngressRoute", "IngressRouteTCP", "IngressRouteUDP", "TraefikService",
    "HTTPRoute", "GRPCRoute", "TCPRoute", "TLSRoute", "UDPRoute",
}
# By the Ingress that serves them, in the order rendered.
PATHS = ("/v1/tenants", "/v1/invitations", "/console")
SERVED_BY = {"identity": PATHS[:2], "identity-console": PATHS[2:]}
BACKEND = {"service": {"name": "identity", "port": {"name": "http"}}}
SERVED = [(by, HOST, path, "Prefix", BACKEND) for by, paths in SERVED_BY.items() for path in paths]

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


def source(container, path, volumes=volumes):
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

# --- the configuration against the door's, Hydra's and Kratos's --------------

CONFIGURED = {
    "listen": {"host", "port"},
    "databaseUrlFile": None,
    "audience": None,
    "door": {"issuer", "jwksUrl", "audience"},
    "hydra": {"adminUrl", "tokenUrl"},
    "kratos": {"adminUrl"},
    "events": set(EVENTS),
    "invitations": set(INVITATIONS),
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


def ory_url(documents, url, server, service, pod_port, path):
    """What is wrong with an address that is to be `path` at one of the
    Services of `server` in `ory`; None where nothing is."""
    deployment = ory_admin.one(documents, "Deployment", server, ORY)
    published, target = ory_admin.resolved_port(ory_admin.one(documents, "Service", service, ORY), deployment)
    if url != f"http://{service}.{ORY}.svc.cluster.local:{published}{path}":
        return f"{url} is not {path or 'the root'} at the Service {service} in {ORY}, on {published}"
    if target != pod_port:
        return f"{url} lands on {target} of {server}'s pods, not {pod_port}"
    return None


def signed_for(rule):
    """The audiences each of a door rule's mutators puts in a token; None for
    one that puts none this can read."""
    found = []
    for mutator in rule["mutators"]:
        claims = re.match(r'\{"aud":(\[[^\]]*\]),', (mutator.get("config") or {}).get("claims", ""))
        found.append(json.loads(claims.group(1)) if claims else None)
    return found


CLIENT_ID = re.compile(r"client_?id", re.IGNORECASE)


def clients(node):
    """(id, audience) of each OAuth client named in a document: by a key
    `client_id` or `clientId`, by a variable ending in CLIENT_ID, or by either
    in a file a ConfigMap holds. The audience is None but where one is declared
    beside the id."""
    if isinstance(node, list):
        for item in node:
            yield from clients(item)
    elif isinstance(node, dict):
        if str(node.get("name", "")).endswith("CLIENT_ID") and "value" in node:
            yield node["value"], None
        for key, value in node.items():
            if CLIENT_ID.fullmatch(str(key)) and isinstance(value, str):
                yield value, node.get("audience")
            else:
                yield from clients(value)
    elif isinstance(node, str) and CLIENT_ID.search(node):
        try:
            held = yaml.safe_load(node)
        except yaml.YAMLError:
            return
        if isinstance(held, (dict, list)):
            yield from clients(held)


def misstreamed(configured, documents, door, rules):
    """What is wrong with the token that is to open the stream."""
    events, out = configured["events"], []
    if events != EVENTS:
        out.append(f"events is {events}, not {EVENTS}")
    for key in ("issuer", "jwksUrl"):
        if events[key] != configured["door"][key]:
            out.append(f"events.{key} is {events[key]}, and door.{key} is {configured['door'][key]}")
    others = {
        "the API's": [configured["audience"]],
        "the door's": [configured["door"]["audience"], *door["authenticators"]["jwt"]["config"]["target_audience"]],
        **{f"the door's rule {r['id']}'s": [a for carried in signed_for(r) for a in carried or []] for r in rules},
    }
    for whose, audiences in others.items():
        if events["audience"] in audiences:
            out.append(f"events.audience is {events['audience']}, which is {whose}")
    for document in documents:
        for client, audience in clients(document):
            if client == events["subject"] and audience != [events["audience"]]:
                out.append(f"events.subject is {client}, a client {name(document)} names for another use, with the audience {audience}")
    return out


def misconfigured(held):
    """What is wrong with (configuration, documents), where the configuration
    is to name the door, Hydra and Kratos as the documents render them."""
    configured, documents = held
    out = []
    keys = {k: set(v) if isinstance(v, dict) else None for k, v in configured.items()}
    if keys != CONFIGURED:
        return [f"the configuration has the keys {keys}, not {CONFIGURED}"]
    door = yaml.safe_load(only(documents, "door", "config.yaml"))
    rules = json.loads(only(documents, "door", "rules.json"))
    issued = [
        r for r in rules
        if urlsplit(r["match"]["url"].replace("http<s?>", "https")).hostname == HOST
    ]
    if not issued:
        out.append(f"the door has no rule for {HOST}")
    for rule in issued:
        for carried in signed_for(rule):
            if carried != [configured["audience"]]:
                out.append(f"audience is {configured['audience']}, and the door's rule {rule['id']} puts {carried} in its token")
    out += misstreamed(configured, documents, door, rules)
    if configured["invitations"] != INVITATIONS:
        out.append(f"invitations is {configured['invitations']}, not {INVITATIONS}")
    asked = door["authenticators"]["jwt"]["config"]["target_audience"]
    if asked != [configured["door"]["audience"]]:
        out.append(f"door.audience is {configured['door']['audience']}, and the door asks {asked} of an access token")
    signer = door["mutators"]["id_token"]["config"]["issuer_url"]
    if configured["door"]["issuer"] != signer:
        out.append(f"door.issuer is {configured['door']['issuer']}, and the door signs as {signer}")
    try:
        for url, server, service, port, path in (
            (configured["door"]["jwksUrl"], "hydra", "hydra-public", PUBLIC_PORT, "/.well-known/jwks.json"),
            (configured["hydra"]["adminUrl"], "hydra", "hydra-admin", ADMIN_PORT, ""),
            (configured["kratos"]["adminUrl"], "kratos", "kratos-admin", KRATOS_ADMIN_PORT, ""),
        ):
            wrong = ory_url(documents, url, server, service, port, path)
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
# And every document that names an OAuth client.
CONFIGURING = NEIGHBOURS + [d for d in everything if d not in NEIGHBOURS and any(clients(d))]


def configure(section, key, value):
    return lambda held: (held[0][section] if section else held[0]).update({key: value})


def retext(key, change):
    """`change` made to the text the one ConfigMap holds at `key`."""
    def apply(held):
        (data,) = [d["data"] for d in held[1] if d["kind"] == "ConfigMap" and key in (d.get("data") or {})]
        changed = change(data[key])
        assert changed != data[key], f"nothing in {key} to break"
        data[key] = changed
    return apply


def named_as(client, **declared):
    """One more document, naming a client."""
    return lambda held: held[1].append({
        "kind": "ConfigMap",
        "metadata": {"name": "another", "namespace": ORY},
        "data": {"another-client.json": json.dumps({"client_id": client, **declared})},
    })


found = misconfigured((configuration, CONFIGURING))
failures += found
if not found:
    declared = copy.deepcopy((configuration, CONFIGURING))
    named_as(EVENTS["subject"], audience=[EVENTS["audience"]])(declared)
    if misconfigured(declared):
        refuse(f"the client {EVENTS['subject']}, declared for the stream alone, is refused")
    show_refused("the configuration", misconfigured, (configuration, CONFIGURING), (
        ("no events", lambda held: held[0].pop("events")),
        ("events without a subject", lambda held: held[0]["events"].pop("subject")),
        ("events with a key `serve` does not take", configure("events", "scope", "events")),
        ("the stream by the API's audience", configure("events", "audience", "https://identity.chug.gy")),
        ("the stream by the door's audience", configure("events", "audience", "https://chug.chug.gy/door")),
        ("the stream by the orchestrator's audience", configure("events", "audience", "https://chug.chug.gy")),
        ("the stream by another issuer", configure("events", "issuer", "https://auth.vteng.io")),
        ("the stream's keys at the admin port", configure("events", "jwksUrl", "http://hydra-admin.ory.svc.cluster.local:4445/.well-known/jwks.json")),
        ("the stream to the CLI's client", configure("events", "subject", "chug")),
        ("a door's rule for another host signing for the stream", retext(
            "rules.json", lambda t: t.replace(r'{\"aud\":[\"https://chug.chug.gy\"]', rf'{{\"aud\":[\"{EVENTS["audience"]}\"]', 1))),
        ("the CLI's client under the stream's id", retext(
            "chug-client.json", lambda t: t.replace('"client_id": "chug"', f'"client_id": "{EVENTS["subject"]}"'))),
        ("the stream's client declared for the door too", named_as(EVENTS["subject"], audience=[EVENTS["audience"], "https://chug.chug.gy/door"])),
        ("an app signing people in as the stream's client", lambda held: held[1].append({
            "kind": "Deployment", "metadata": {"name": "another", "namespace": "headlamp"},
            "spec": {"env": [{"name": "OIDC_CLIENT_ID", "value": EVENTS["subject"]}]}})),
        ("no invitations", lambda held: held[0].pop("invitations")),
        ("invitations through another relay", lambda held: held[0]["invitations"]["relay"].update(host="smtp.example.com")),
        ("invitations by STARTTLS's port", lambda held: held[0]["invitations"]["relay"].update(port=587)),
        ("invitations from another address", lambda held: held[0]["invitations"]["sender"].update(address="no-reply@chug.gy")),
        ("a link to another host", configure("invitations", "link", "https://identity.chug.gy/invitations/")),
        ("no audience", lambda held: held[0].pop("audience")),
        ("a key `serve` does not take", configure("hydra", "publicUrl", "https://auth.chug.gy")),
        ("another product's audience", configure(None, "audience", "https://chug.chug.gy")),
        ("the audience with a slash", configure(None, "audience", "https://identity.chug.gy/")),
        ("another door audience", configure("door", "audience", "https://identity.chug.gy")),
        ("another issuer", configure("door", "issuer", "https://auth.vteng.io")),
        ("the keys at the admin port", configure("door", "jwksUrl", "http://hydra-admin.ory.svc.cluster.local:4445/.well-known/jwks.json")),
        ("the public port as the admin's", configure("hydra", "adminUrl", "http://hydra-public.ory.svc.cluster.local:4444")),
        ("Kratos's admin port", configure("hydra", "adminUrl", "http://kratos-admin.ory.svc.cluster.local:4434")),
        ("tokens at gtr's Hydra", configure("hydra", "tokenUrl", "https://auth.vteng.io/oauth2/token")),
        ("the admin Service on Hydra's public port", lambda held: ory_admin.one(held[1], "Service", "hydra-admin", ORY)["spec"]["ports"][0].update(targetPort="public")),
        ("no Kratos", lambda held: held[0].pop("kratos")),
        ("Kratos without its admin URL", lambda held: held[0]["kratos"].pop("adminUrl")),
        ("Kratos's public port", configure("kratos", "adminUrl", "http://kratos-public.ory.svc.cluster.local:4433")),
        ("Kratos's public port at its admin Service", configure("kratos", "adminUrl", "http://kratos-admin.ory.svc.cluster.local:4433")),
        ("Hydra's admin Service as Kratos's", configure("kratos", "adminUrl", "http://hydra-admin.ory.svc.cluster.local:4445")),
        ("Kratos in another namespace", configure("kratos", "adminUrl", "http://kratos-admin.identity.svc.cluster.local:4434")),
        ("a key beside Kratos's admin URL", configure("kratos", "publicUrl", "https://auth.chug.gy")),
        ("Kratos's admin Service on its public port", lambda held: ory_admin.one(held[1], "Service", "kratos-admin", ORY)["spec"]["ports"][0].update(targetPort="public")),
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

# --- the relay's token --------------------------------------------------------


def misheld(held):
    """What is wrong with who holds the relay's token, in (pod, mapping into
    the namespace by Secret)."""
    pod, mapped = held
    out, volumes = [], {v["name"]: v for v in pod.get("volumes") or []}
    for container, wanted in [(c, {OWNER}) for c in pod["initContainers"]] + [(c, {APP, RELAY}) for c in pod["containers"]]:
        mounted = [volumes.get(m["name"]) or {} for m in container.get("volumeMounts") or []]
        secrets = {s for volume in mounted for s in projected_secrets(volume)}
        if secrets != wanted:
            out.append(f"container {container['name']} mounts the Secrets {sorted(secrets)}, not {sorted(wanted)} alone")
    file = INVITATIONS["relay"]["passwordFile"]
    for container in pod["containers"]:
        volume, relative = source(container, file, volumes)
        got = secret_item(volume, relative)
        if got != (RELAY, TOKEN_KEY):
            out.append(f"container {container['name']} reads {file} from {got}, not {RELAY}'s {TOKEN_KEY}")
    external = mapped.get(RELAY) or {}
    data = [((e.get("remoteRef") or {}).get("key"), e.get("secretKey")) for e in external.get("data") or []]
    if data != [(TOKEN_VAULT, TOKEN_KEY)] or "template" in (external.get("target") or {}):
        out.append(f"{RELAY} in {NAMESPACE} maps {data}, not {TOKEN_VAULT} alone, as it is")
    return out


def pod_volume(held, wanted):
    return next(v for v in held[0]["volumes"] if v["name"] == wanted)


def mounts(held, containers):
    return held[0][containers][0]["volumeMounts"]


def relay_mount(held):
    return next(m for m in mounts(held, "containers") if m["name"] == "relay")


found = misheld((pod, mapped))
failures += found
if not found:
    show_refused("the relay's token", misheld, (pod, mapped), (
        ("`migrate` mounting it", lambda h: mounts(h, "initContainers").append(relay_mount(h))),
        ("`migrate` given it beside the owner's URL", lambda h: pod_volume(h, "owner-database").update(
            projected={"sources": [{"secret": {"name": OWNER}}, {"secret": {"name": RELAY}}]})),
        ("`serve` without it", lambda h: mounts(h, "containers").remove(relay_mount(h))),
        ("`serve` finding it at another path", lambda h: relay_mount(h).update(mountPath="/var/run/relay")),
        ("another key at its path", lambda h: pod_volume(h, "relay")["secret"]["items"][0].update(key="password")),
        ("all of Kratos's Secret in its place", lambda h: pod_volume(h, "relay")["secret"].update(secretName="kratos")),
        ("nothing mapped", lambda h: h[1].pop(RELAY)),
        ("another vault value", lambda h: h[1][RELAY]["data"][0]["remoteRef"].update(key="kratos-secrets-cipher")),
        ("a second vault value beside it", lambda h: h[1][RELAY]["data"].append(
            {"secretKey": "cipher", "remoteRef": {"key": "kratos-secrets-cipher"}})),
    ))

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

# --- the Service, and its route ---------------------------------------------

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


def named(node, namespace):
    """Every (namespace, name) a part of a route written in `namespace` names."""
    if isinstance(node, list):
        for item in node:
            yield from named(item, namespace)
    elif isinstance(node, dict):
        if isinstance(node.get("name"), str):
            yield node.get("namespace") or namespace, node["name"]
        for value in node.values():
            yield from named(value, namespace)


def misrouted(documents):
    """What the routes in the namespace, those anywhere naming HOST and those
    anywhere to this Service serve, where it is not SERVED alone; None where it
    is."""
    served = []
    # The Service, and every ExternalName that is it or a name in its namespace.
    ours = {(NAMESPACE, DEPLOYMENT)} | {
        (d["metadata"].get("namespace"), d["metadata"]["name"])
        for d in documents
        if d.get("kind") == "Service" and d["spec"].get("externalName", "").split(".")[1:2] == [NAMESPACE]
    }
    for route in documents:
        namespace = route["metadata"].get("namespace")
        to_us = not ours.isdisjoint(named(route["spec"], namespace))
        if route["kind"] in ROUTES and (namespace == NAMESPACE or to_us):
            served.append(name(route))
        if route["kind"] != "Ingress":
            continue
        ingress, ispec = route, route["spec"]
        rules = ispec.get("rules") or []
        if namespace != NAMESPACE and not to_us and not any(r.get("host") == HOST for r in rules):
            continue
        if "defaultBackend" in ispec:
            served.append((ingress["metadata"]["name"], None, None, None, ispec["defaultBackend"]))
        for rule in rules:
            for path in (rule.get("http") or {}).get("paths") or [{}]:
                served.append((ingress["metadata"]["name"], rule.get("host"), path.get("path"), path.get("pathType"), path.get("backend")))
    return None if served == SERVED else served


def own(documents, wanted="identity"):
    return next(d for d in documents if d["kind"] == "Ingress" and (d["metadata"].get("namespace"), d["metadata"]["name"]) == (NAMESPACE, wanted))


def paths(ingresses, of="identity"):
    return own(ingresses, of)["spec"]["rules"][0]["http"]["paths"]


def elsewhere(kind, spec):
    """One more document, in another namespace."""
    return lambda documents: documents.append({"kind": kind, "metadata": {"name": "other", "namespace": "chuggy"}, "spec": spec})


def by_external_name(documents):
    """An Ingress in another namespace, at another host, to this Service."""
    elsewhere("Service", {"type": "ExternalName", "externalName": f"{DEPLOYMENT}.{NAMESPACE}.svc.cluster.local"})(documents)
    elsewhere("Ingress", {"rules": [{"host": "other.chug.gy", "http": {"paths": [
        {"path": EVENTS_PATH, "pathType": "Prefix", "backend": {"service": {"name": "other", "port": {"number": PORT}}}}]}}]})(documents)


ROUTED = [d for d in everything if d.get("kind") in {"Ingress", "Service"} | ROUTES]
served = misrouted(ROUTED)
if served is not None:
    refuse(f"the routes to {NAMESPACE} and {HOST} serve {served}, not {SERVED} alone")
else:
    for breakage, change in (
        ("no Ingress", lambda i: i.remove(own(i))),
        ("the whole host", lambda i: paths(i)[0].update(path="/")),
        ("widened to /v1", lambda i: paths(i)[0].update(path="/v1")),
        ("the stream in its place", lambda i: paths(i)[0].update(path=EVENTS_PATH)),
        ("the stream beside it", lambda i: paths(i).append(dict(paths(i)[0], path=EVENTS_PATH))),
        ("the stream at another host, by an ExternalName", by_external_name),
        ("the stream at another host, by an IngressRoute", elsewhere("IngressRoute", {"routes": [
            {"match": f"Path(`{EVENTS_PATH}`)", "services": [{"name": DEPLOYMENT, "namespace": NAMESPACE, "port": PORT}]}]})),
        ("the stream at another host, by an HTTPRoute", elsewhere("HTTPRoute", {"rules": [
            {"backendRefs": [{"name": DEPLOYMENT, "namespace": NAMESPACE, "port": PORT}]}]})),
        ("another kind of route in the namespace", lambda i: i.append(
            {"kind": "IngressRouteTCP", "metadata": {"name": "other", "namespace": NAMESPACE}, "spec": {}})),
        ("no invitations", lambda i: paths(i).pop(1)),
        ("one invitation alone", lambda i: paths(i)[1].update(pathType="Exact")),
        ("the invitations twice", lambda i: paths(i).append(paths(i)[1])),
        ("no console", lambda i: i.remove(own(i, "identity-console"))),
        ("the console in the other Ingress", lambda i: paths(i).append(paths(i, "identity-console").pop())),
        ("the whole host in the console's place", lambda i: paths(i, "identity-console")[0].update(path="/")),
        ("/console alone and not what is under it", lambda i: paths(i, "identity-console")[0].update(pathType="Exact")),
        ("the stream beside the console", lambda i: paths(i, "identity-console").append(dict(paths(i)[0], path=EVENTS_PATH))),
        ("/check beside it", lambda i: paths(i).append(dict(paths(i)[0], path="/check"))),
        ("a second host", lambda i: own(i)["spec"]["rules"].append(dict(own(i)["spec"]["rules"][0], host="other.chug.gy"))),
        ("every other host, by a default backend", lambda i: own(i)["spec"].update(defaultBackend=BACKEND)),
        ("another Service", lambda i: paths(i)[0]["backend"]["service"].update(name="other")),
        ("the host in another namespace too", lambda i: i.append(
            dict(copy.deepcopy(own(i)), metadata={"name": "other", "namespace": "chuggy"}))),
    ):
        copied = copy.deepcopy(ROUTED)
        change(copied)
        if misrouted(copied) is None:
            refuse(f"the route: the broken copy `{breakage}` is not refused")

# --- the door's pods, Traefik's and the orchestrator's in; DNS, Postgres, the relay, Hydra and Kratos out -----------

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


# What is outside the cluster, by its port.
OUTSIDE = {5432: "postgres", 465: "the relay"}


def kind_of(rule):
    ports, peers = rule.get("ports") or [], rule.get("to") or []
    if not ports or not peers or any("endPort" in p for p in ports):
        return None
    pairs = {(p.get("protocol", "TCP"), p.get("port")) for p in ports}
    if pairs <= {("UDP", 53), ("TCP", 53)} and all(peer == KUBE_DNS for peer in peers):
        return "dns"
    outside = next((what for port, what in OUTSIDE.items() if pairs == {("TCP", port)}), None)
    if outside and all(set(peer) == {"ipBlock"} for peer in peers):
        for peer in peers:
            block = peer["ipBlock"]
            inside = ipaddress.ip_network(block["cidr"])
            excepted = [ipaddress.ip_network(e) for e in block.get("except") or []]
            for network in CLUSTER:
                if network.overlaps(inside) and not any(network.subnet_of(e) for e in excepted):
                    return None
        return outside
    if pairs == {("TCP", PUBLIC_PORT), ("TCP", ADMIN_PORT)} and all(peer == HYDRA for peer in peers):
        return "hydra"
    if pairs == {("TCP", KRATOS_ADMIN_PORT)} and all(peer == KRATOS for peer in peers):
        return "kratos"
    return None


def mislet(policies):
    """What is wrong with where the policies let the pods go."""
    out, kinds = [], set()
    for policy in policies:
        for rule in policy["spec"].get("egress") or []:
            kind = kind_of(rule)
            if kind is None:
                out.append(
                    f"{name(policy)} lets out {rule}, which is neither 53 to kube-dns, 5432 or 465 outside the cluster, "
                    f"{PUBLIC_PORT} and {ADMIN_PORT} to Hydra's pods, nor {KRATOS_ADMIN_PORT} to Kratos's"
                )
            kinds.add(kind)
    missing = {"dns", "hydra", "kratos", *OUTSIDE.values()} - kinds
    if missing:
        out.append(f"{NAMESPACE}'s policies do not let out {sorted(missing)}")
    return out


def misadmitted(policies):
    """What is wrong with whom the policies admit."""
    out, rules = [], [(p, r) for p in policies for r in p["spec"].get("ingress") or []]
    for policy, rule in rules:
        if rule not in (THE_DOOR, TRAEFIK, THE_ORCHESTRATOR):
            out.append(f"{name(policy)} admits {rule}, neither the door's pods, Traefik's nor the orchestrator's to {PORT} alone")
    for who, wanted in (("the door's", THE_DOOR), ("Traefik's", TRAEFIK), ("the orchestrator's", THE_ORCHESTRATOR)):
        if not any(rule == wanted for _, rule in rules):
            out.append(f"no policy in {NAMESPACE} admits {who} pods to {PORT} alone")
    return out


def admitting(policies):
    return next(p["spec"]["ingress"] for p in policies if p["spec"].get("ingress"))


def readers(policies):
    return admitting(policies)[admitting(policies).index(THE_ORCHESTRATOR)]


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
        ("the orchestrator not admitted", lambda p: admitting(p).remove(THE_ORCHESTRATOR)),
        ("the orchestrator's API alone", lambda p: readers(p)["from"].pop(1)),
        ("all of `chug`", lambda p: readers(p)["from"][0].pop("podSelector")),
        ("all of `chug`, by an empty selector", lambda p: readers(p)["from"][0].update(podSelector={})),
        ("all of `chug`, by a rule beside it", lambda p: admitting(p).append(
            {"from": [{"namespaceSelector": pods(CHUG, "")["namespaceSelector"]}], "ports": THE_ORCHESTRATOR["ports"]})),
        ("another app of `chug`", lambda p: readers(p)["from"].append(pods(CHUG, "chug-migrate"))),
        ("the orchestrator's label in any namespace", lambda p: readers(p)["from"][0].update(namespaceSelector={})),
        ("the orchestrator on every port", lambda p: readers(p).pop("ports")),
        ("the orchestrator on another port too", lambda p: readers(p)["ports"].append({"protocol": "TCP", "port": 9090})),
    ):
        copied = copy.deepcopy(policies)
        change(copied)
        if not misadmitted(copied):
            refuse(f"who is admitted: the broken copy `{breakage}` is not refused")


def misread(workloads):
    """What is wrong with which workloads run pods THE_ORCHESTRATOR admits."""
    admitted = sorted(
        name(w)
        for w in workloads
        if w["metadata"].get("namespace") == CHUG
        and any(ory_admin.selects(p["podSelector"], ory_admin.pod_labels(w), name(w)) for p in THE_ORCHESTRATOR["from"])
    )
    wanted = [f"Deployment {CHUG}/{reader}" for reader in READERS]
    return [] if admitted == wanted else [f"the orchestrator's rule admits the pods of {admitted}, not of {wanted}"]


def relabel(workload, app):
    return lambda workloads: next(
        w for w in workloads if w["metadata"]["name"] == workload
    )["spec"]["template"]["metadata"]["labels"].update(app=app)


WORKLOADS = [d for d in everything if d.get("kind") in POD_KINDS]
found = misread(WORKLOADS)
failures += found
if not found:
    show_refused("whose pods the orchestrator's are", misread, WORKLOADS, (
        ("the API's pods labelled otherwise", relabel("chug-api", "chug")),
        ("the effects' pods labelled otherwise", relabel("chug-effects", "chug")),
        ("the migration's pods labelled as the API's", relabel("chug-migrate", "chug-api")),
    ))


def to_ory(server):
    return lambda policies: next(r for p in policies for r in p["spec"].get("egress") or [] if server in (r.get("to") or []))


to_hydra, to_kratos = to_ory(HYDRA), to_ory(KRATOS)


def to_relay(policies):
    return next(r for p in policies for r in p["spec"].get("egress") or [] if r["ports"] == [{"protocol": "TCP", "port": 465}])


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
        ("Kratos not reached", lambda p: next(q for q in p if q["spec"].get("egress"))["spec"]["egress"].remove(to_kratos(p))),
        ("Kratos's public port too", lambda p: to_kratos(p)["ports"].append({"protocol": "TCP", "port": 4433})),
        ("Kratos on every port", lambda p: to_kratos(p).pop("ports")),
        ("all of `ory` on Kratos's port", lambda p: to_kratos(p)["to"][0].pop("podSelector")),
        ("Kratos's label in any namespace", lambda p: to_kratos(p)["to"][0].update(namespaceSelector={})),
        ("Keto beside Kratos", lambda p: to_kratos(p)["to"].append(pods(ORY, "keto"))),
        ("the relay not reached", lambda p: next(q for q in p if q["spec"].get("egress"))["spec"]["egress"].remove(to_relay(p))),
        ("the relay's port on the cluster's pods and Services", lambda p: to_relay(p)["to"][0]["ipBlock"].pop("except")),
        ("the relay's port on the cluster's Services", lambda p: to_relay(p)["to"][0]["ipBlock"]["except"].pop()),
        ("the relay on every port", lambda p: to_relay(p).pop("ports")),
        ("the relay on 587 too", lambda p: to_relay(p)["ports"].append({"protocol": "TCP", "port": 587})),
        ("Postgres's port and the relay's in one rule", lambda p: to_relay(p)["ports"].append({"protocol": "TCP", "port": 5432})),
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
        # What a policy admitting this service is: the pods it selects, and the one port.
        ours = [
            ({"matchLabels": ory_admin.one(documents, "Service", service, ORY)["spec"]["selector"]}, port)
            for _, service, port, callers in CALLERS if IDENTITY in callers
        ]
    except SystemExit as error:
        return out + [str(error)]
    for policy in admitting:
        for rule in policy["spec"].get("ingress") or []:
            if IDENTITY not in (rule.get("from") or []):
                continue
            port = next((port for selector, port in ours if policy["spec"].get("podSelector") == selector), None)
            if port is None:
                out.append(f"{name(policy)} selects {policy['spec'].get('podSelector')}, not Hydra's pods alone or Kratos's alone")
            if rule != {"from": [IDENTITY], "ports": [{"protocol": "TCP", "port": port}]}:
                out.append(f"{name(policy)} admits {NAMESPACE}'s pods by {rule}, not them alone to that server's admin port alone")
    return out


def opening(documents, port):
    """The policy that admits this service to one admin port."""
    return next(
        d for d in documents
        if d["kind"] == "NetworkPolicy" and any(IDENTITY in (r.get("from") or []) and takes(r, port) for r in d["spec"].get("ingress") or [])
    )


def rule_of(documents, port):
    return opening(documents, port)["spec"]["ingress"][0]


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
    refuse(f"`ory`'s admin ports admit {IDENTITY}, which are not {DEPLOYMENT}'s pods, labelled {labels}")
found = misopened(NEIGHBOURS)
failures += found
if not found:
    show_refused("`ory`'s admin ports", misopened, NEIGHBOURS, (
        ("this service on Keto's write port", also("keto", 4467)),
        ("this service on Kratos's admin port, in Hydra's rule", lambda d: rule_of(d, ADMIN_PORT)["ports"].append({"protocol": "TCP", "port": KRATOS_ADMIN_PORT})),
        ("this service on Kratos's public port too", lambda d: rule_of(d, KRATOS_ADMIN_PORT)["ports"].append({"protocol": "TCP", "port": 4433})),
        ("the access plane not on Kratos's admin port", lambda d: [
            p["spec"]["ingress"].remove(r) for p in d if p["kind"] == "NetworkPolicy"
            for r in list(p["spec"].get("ingress") or []) if ACCESS_PLANE in (r.get("from") or [])]),
        ("a third namespace, by the port's name", also("hydra", "admin", pods("chug", "chug"))),
        *((f"{server}'s, {how}", change) for server, port in (("hydra", ADMIN_PORT), ("kratos", KRATOS_ADMIN_PORT)) for how, change in (
            ("this service not admitted", lambda d, port=port: d.remove(opening(d, port))),
            ("all of its namespace", lambda d, port=port: rule_of(d, port)["from"][0].pop("podSelector")),
            ("all of its namespace, by an empty selector", lambda d, port=port: rule_of(d, port)["from"][0].update(podSelector={})),
            ("its label in any namespace", lambda d, port=port: rule_of(d, port)["from"][0].update(namespaceSelector={})),
            ("a third namespace, in its rule", lambda d, port=port: rule_of(d, port)["from"].append(pods("chug", "chug"))),
            ("a third namespace, by a policy", also(server, port, pods("chug", "chug"))),
            ("another pod of its namespace, by a policy", also(server, port, pods(NAMESPACE, "other"))),
            ("everyone", lambda d, port=port: rule_of(d, port).pop("from")),
            ("every port", lambda d, port=port: rule_of(d, port).pop("ports")),
            ("every pod of `ory` selected", lambda d, port=port: opening(d, port)["spec"].update(podSelector={})),
        )),
    ))

if failures:
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
print(f"AKS identity: {DEPLOYMENT}, two replicas, migrate as the owner and serve as the app and alone with the relay's token, the door's pods, Traefik's and the orchestrator's alone in, {' and '.join(PATHS)} at {HOST} alone routed, configured as the door, Hydra and Kratos are, its stream one client's, each admin port in `ory` its callers' alone, held")
