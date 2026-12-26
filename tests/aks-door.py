#!/usr/bin/env python3
"""Refuse a door, Ory Oathkeeper in front of https://chug.chug.gy
and https://identity.chug.gy, that lets a request through without asking the
identity service, takes a token that is not Hydra's access token for the door, signs with a key
Hydra does not publish, lets a private key into `ory`, or is reached by
anything but Traefik, read off what `kubectl kustomize` renders of every AKS
layer, and then run: its rules in Oathkeeper, identity.chug.gy's Middlewares
in Traefik, its public set's template in helm and its Job's script against a
stand-in Hydra.

    aks-door.py <repository root> <oathkeeper> <helm> <traefik> <work directory>

THE LAYER. cluster/aks/flux/ declares the layer `door`, which applies
./cluster/aks/door from `fabric`, substitutes from `azure-settings`, waits on
nothing and is `force`d, so its Job runs again when its template changes. It
makes the namespace `door`, enforcing `restricted`, and renders in `ory` the
Job `door-publish-keys` and its script's ConfigMap, and nothing else outside
`door`.

THE DOOR. The one pod workload in `door` is the Deployment `door`:
oryd/oathkeeper:v26.2.0 by digest, `serve --config`, two replicas spread
over zones and required to be, rolled with none unavailable, a budget
keeping one, ranked by `chuggy-serving`, no API token anywhere in the
namespace, a read-only root, no escalation and no capability. Startup and
liveness probe /health/alive and readiness /health/ready, on the
configuration's API port. The namespace's one Service is ClusterIP on that
port alone; no container declares, and no Service anywhere reaches, the
proxy port; nothing in any layer routes to the door: no Ingress or route in
`door`, and none anywhere naming it, nor any Middleware but the two below.

THE ROUTES. The Middlewares `door` in `chug`, for chug.chug.gy, and `door` in
`identity`, for identity.chug.gy, are each a forwardAuth to the door's
/decisions, on its API port, that trusts no forwarded header of a client's
and passes on the Authorization and Cookie the door answers with, and nothing
more or less. An Ingress serves each host, and every one in any layer that
does, by name, by wildcard or by naming no host, serves it alone and names
that host's Middlewares alone: chug.chug.gy's `invitation` and then its `door`, and identity.chug.gy's
`console-origin` and then its `door`, but at /console, which is served too,
its `door` alone; no other names either `door`, and no other kind of route, nor a chart's values, names the hosts. What
the Ingresses reach is tests/aks-chug.py's and tests/aks-identity.py's.

THE INVITATION'S LINK. The Middleware `invitation` in `chug` is a
`redirectRegex` and nothing else. RUN in Traefik, before the door: the link the
identity service mails, https://chug.chug.gy/invitations/<id>, by GET and HEAD,
with a session and without, is a redirect to Kratos's sign-in that returns to
https://chug.chug.gy/#/invitations/<id>, whatever its query, asking neither the
door nor the server; every other path, one that only resembles the link among
them, is the door's as it was.

THE CONSOLE'S ORIGIN. The Middleware `console-origin` in `identity` is
`headers` that allow the origin https://chug.chug.gy, whole and alone, with
credentials, by GET and POST and with the request header Content-Type, and add
`Vary: Origin`, and nothing else. RUN in the Traefik release the platform
layer installs, with the Middlewares the Ingress
names in the order it names them, in front of the rules in Oathkeeper: that
origin's GET and POST with a session reach the service with the door's token
and no cookie, and they, the door's 401, its 403 and its 404 name the origin
and allow credentials; its preflight is answered by Traefik, for GET and POST
and Content-Type alone, asking no one; any other origin, `null` and none are
named by no Access-Control-Allow-Origin, and their POST with a session is 403
and never reaches the service; a POST with Hydra's access token and neither
cookie nor origin does, but at an invitation; and of every spelling of a path
with a session alone, the service is sent /v1/tenants, a tenant's
/invitations and an invitation, by POST a tenant's /end, an invitation's
/cancel and its /accept, or one of them with a slash at its end, and no other.
At /console no answer names any origin, https://chug.chug.gy among them, and
no preflight is allowed; a GET with a session, and a POST with one from
https://identity.chug.gy alone, reach the service with the door's token and no
cookie, and a browser that is not signed in is sent to sign in.

THE CONFIGURATION is a generated ConfigMap's file, as the container's mounts
resolve `--config`, and its rules the same ConfigMap's file its
`access_rules` names. Its authenticators are `noop`, `jwt` and
`cookie_session` alone, its authorizers `allow` and `remote_json`, its
mutators `noop` and `id_token`, and it has no hydrator. `jwt` reads its keys
at a URL that resolves to Hydra's public Service and takes RS256 tokens from
https://auth.chug.gy for https://chug.chug.gy/door alone. `cookie_session` asks, by GET and only when `ory_kratos_session` came, a URL
that resolves to Kratos's public Service in `ory`; `remote_json` asks one
that resolves to the identity Service; each to the port its pods serve. The
token's issuer is https://auth.chug.gy and it lives five minutes, signed
with a key file that resolves to the Secret `door-keys`'s `jwks`. A sign-in
the door starts returns to https://chug.chug.gy, unless the rule says
otherwise, and Kratos allows that and https://identity.chug.gy.

THE RULES. For the orchestrator, `chug-tenant` and `chug-page` authenticate by
`jwt` and then `cookie_session`, ask `remote_json` of the product
https://chug.chug.gy, sign with `id_token` for that audience alone and send a
browser to sign in returning to it; `chug-files`, `chug-file-upload`,
`chug-sign-in`, `chug-client` and `chug-job-identity`, a tenant's discovery
document and key set, are open: `noop`, `allow` and `noop`, by GET
and HEAD alone but `chug-file-upload`, by PUT alone. Each is on chug.chug.gy
alone and either scheme. On identity.chug.gy alone, `identity-machines`, by
GET and POST alone, authenticates by `jwt` alone, and `identity-tenants`,
/v1/tenants exactly and by GET and POST alone, and `identity-tenant-end`,
/v1/tenants/<tenant>/end exactly and by POST alone, by `jwt` and then
`cookie_session`, asking of the tenant "" and of the path's. So, of the path's
tenant, are `identity-invitations`, /v1/tenants/<tenant>/invitations by GET
and POST, and `identity-invitation-cancel`, /<id>/cancel below it by POST.
`identity-invitation`, /v1/invitations/<id> by GET, and
`identity-invitation-accept`, /accept below it by POST, authenticate by
`cookie_session` alone and ask of the tenant "". An id is a UUID. Each asks
`remote_json`, the first of the product https://identity.chug.gy and the
others of https://chug.chug.gy, the origin whose page may act with a session
there; each signs with `id_token` for the audience https://identity.chug.gy
alone and refuses in JSON alone. `identity-console`, /console and what is
below it by GET, HEAD and POST, authenticates by `cookie_session` alone, asks
of the tenant "" and the product https://identity.chug.gy, signs for that
audience alone, and sends a browser to sign in returning to
https://identity.chug.gy/console. The invitation's two alone, of every rule, sign
`verifiable_addresses`, the list Kratos holds of the session's person. RUN in
Oathkeeper with stand-ins for Hydra's public keys, Kratos and the identity
service at the configured addresses, through a proxy, with the configuration
as rendered but for the two files' paths and the two ports. At chug.chug.gy,
every request but an open one asks Kratos by GET with the session cookie, or
takes Hydra's access token for the door, and then asks the identity service,
with the person, the tenant the URL names, the product, the method, the origin
and whether a cookie came; a refusal there is 403; a browser without either is
sent to sign in and anything else is 401; an ID token, an expired token,
another audience's, another issuer's, another key's and the door's own token
sent back are 401 asking no one but Hydra for its keys; an open one is let
through asking no one; every other host is 404; a client's own X-Chuggy-Claims
and a path climbing out of /files/ change nothing; and the token is RS256,
signed by the set's last key, which the published set carries, for
https://chug.chug.gy, from https://auth.chug.gy, for five minutes. At
identity.chug.gy, a tenant's /machines and below it take Hydra's access token
for the door, ask the identity service of the tenant the path names and are
given a token for https://identity.chug.gy alone, another than chug.chug.gy's
to the same person; a refusal there is 403; no token, a cookie alone, an ID
token, another audience's and the door's own sent back are 401 in JSON, a
browser's too, asking neither Kratos nor the identity service. GET and POST of
/v1/tenants take that token or a session, ask the identity service of the
tenant "" and are given a token for https://identity.chug.gy alone whose
tenant is ""; a POST with a session from any origin but https://chug.chug.gy,
or from none, is 403, by the service's own rule of origins, which its stand-in
keeps; without either, with a session that has ended or with any of those
other tokens it is 401 in JSON, a browser's too, not asking the identity
service. POST of a tenant's /end is the same, but asked of the tenant the path
names, whose token it is given, and 403 where the service refuses it; so are
GET and POST of its /invitations and POST of an invitation's /cancel. GET of
an invitation and POST of its /accept are as /v1/tenants is, but Hydra's token
is 401 there, and their token's `verifiable_addresses` is the session's list
whole: with an address verified, one not, both, and one holding quotes, braces
and a template's; and [] where the list is empty, null or missing. No other
token has that claim, and headers named like it or like X-Chuggy-Claims, and
Hydra's token claiming it, alone or beside the session, put nothing into any.
A query string changes nothing either asks or signs. A machine's /end is its
tenant's machines' and takes no session. GET, HEAD and POST of /console and
below it take a session, one beside Hydra's token too, ask of the tenant "" and
the product https://identity.chug.gy and are given that audience's token; a
POST from any other origin, https://chug.chug.gy among them, or from none, is
403; and without a live session, Hydra's token alone among them, a browser is
sent to sign in and back to https://identity.chug.gy/console, and anything else
is 401 in JSON, neither asking the identity service. Any other path or method is 404
asking no one, /check, /healthz, /readyz, a path with an encoded character and
one a dot segment takes out of /machines among them. Oathkeeper resolves
doubled slashes and dot segments, and drops a slash at the end, before it
matches, so one that comes to a tenant's machines is that path, asked of that
tenant, and one that comes to /v1/tenants, to a tenant's /end or to an
invitation is that. Oathkeeper answers a request two rules match 500, so none
let through here matches two.

THE KEY. The vault's `door-keys-jwks` is mapped whole into `door` alone, as
`door-keys`, and into `ory` only as the input of `door-public-keys`'s
template, which replaces it, writes `jwks.json` alone and picks public
members alone. RUN in helm over a set of private keys, it writes each key's
`kty`, `kid`, `use`, `alg`, `n` and `e` and nothing else.

ITS PUBLICATION. The Job in `ory` runs the rendered script on
`door-public-keys`'s `jwks.json` against URLs that resolve to Hydra's admin
and public Services, as a pod `ory`'s policies admit to the admin port.
Hydra is told to broadcast gtr's two sets, which gtr's file still names, and
`chuggy.door`. RUN against a stand-in Hydra, the script PUTs the set the
template made to /admin/keys/chuggy.door and exits 0 when Hydra holds it
and publishes it, and 1 when Hydra keeps another key in the set, does not
publish one, or publishes a private member; a set carrying a private member
is refused, 2, before anything is sent.

THE NETWORK. A policy in `door` isolates every pod there both ways; it
admits Traefik's pods in `kube-system` to the API port and nothing else, and
lets out the resolver, Hydra's and Kratos's public ports and the identity
service's,
each as the pods the Service selects and the port it targets, and nothing
else. The identity service admits the door's pods, Traefik's and the
orchestrator's two, by its policies, each by their labels, and no other pod;
Kratos's public port admits the door's.

EACH CHECK IS SHOWN FAILING. Every check below is run over the render, which
it must pass, and over one broken copy of it, which it must refuse; each run
is given a broken copy too.

WHAT THIS CANNOT SEE: what Traefik sends the door and does with its answer at
chug.chug.gy; that Traefik reads the Middlewares and the Ingress from
Kubernetes as it does from the file it is run on here;
that the vault's set is what this assumes; that Hydra grants the door's
audience to the `chug` client alone; Hydra itself, Kratos
itself and the identity service itself; and what the CNI does with the
policies, which only the cluster shows.
"""

import base64
import copy
import hashlib
import http.client
import importlib.util
import json
import os
import posixpath
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
OATHKEEPER, HELM, TRAEFIK_BINARY = sys.argv[2], sys.argv[3], sys.argv[4]
WORK = Path(sys.argv[5]).resolve()
AKS = ROOT / "cluster" / "aks"

LAYER, LAYER_PATH, NAMESPACE, DEPLOYMENT = "door", "./cluster/aks/door", "door", "door"
JOB, JOB_CONFIGMAP = "door-publish-keys", "door-publish-keys"
KEYS_SECRET, KEYS_KEY, VAULT = "door-keys", "jwks", "door-keys-jwks"
PUBLIC_SECRET, PUBLIC_KEY = "door-public-keys", "jwks.json"
IMAGE = re.compile(r"oryd/oathkeeper:v26\.2\.0@sha256:[0-9a-f]{64}")
PRODUCT, HOST, ISSUER = "https://chug.chug.gy", "chug.chug.gy", "https://auth.chug.gy"
# A host of chug.gy's that the door does not know.
OTHER_PRODUCT, OTHER_HOST = "https://next.chug.gy", "next.chug.gy"
DOOR_AUDIENCE = "https://chug.chug.gy/door"
# The orchestrator's rules: those that sign, and the open ones' methods.
SIGNED = {"chug-tenant", "chug-page"}
OPEN = {"chug-files": ["GET", "HEAD"], "chug-file-upload": ["PUT"], "chug-sign-in": ["GET", "HEAD"], "chug-client": ["GET", "HEAD"], "chug-job-identity": ["GET", "HEAD"]}
IDENTITY_PRODUCT, IDENTITY_HOST = "https://identity.chug.gy", "identity.chug.gy"
IDENTITY_RULE, TENANTS_RULE, TENANTS = "identity-machines", "identity-tenants", "/v1/tenants"
END_RULE = "identity-tenant-end"
INVITATIONS_RULE, CANCEL_RULE = "identity-invitations", "identity-invitation-cancel"
INVITATION_RULE, ACCEPT_RULE = "identity-invitation", "identity-invitation-accept"
SLUG, UUID = "<[a-z0-9-]+>", "<[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}>"
# What a rule asks of as the tenant when that is the one its path names.
PATH_TENANT = '"tenant":{{ printIndex .MatchContext.RegexpCaptureGroups 1 | toJson }},'
NO_TENANT = '"tenant":"",'
# What a rule puts in its token beside the audience: what the identity service
# answered, and before it, by the invited person's rules alone, the addresses
# Kratos holds of the session's person.
ANSWERED = '{{ .Header.Get "X-Chuggy-Claims" | trimPrefix "{" }}'
ADDRESSES = '"verifiable_addresses":{{ .Extra.identity.verifiable_addresses | default list | toJson }},'
INVITED = {INVITATION_RULE, ACCEPT_RULE}
CONSOLE_RULE, CONSOLE = "identity-console", "/console"
BELOW = "<(/[A-Za-z0-9._~-]+)*>"


def exactly(path):
    return re.compile(re.escape(f"http<s?>://{IDENTITY_HOST}{path}"))


# identity.chug.gy's rules: the URLs each matches, its methods, its
# authenticators, the product it asks of and, where it is held here and not
# by the run alone, the tenant.
IDENTITY_RULES = {
    IDENTITY_RULE: (re.compile(re.escape(f"http<s?>://{IDENTITY_HOST}{TENANTS}/") + ".+"), ["GET", "POST"], ["jwt"], IDENTITY_PRODUCT, None),
    TENANTS_RULE: (exactly(TENANTS), ["GET", "POST"], ["jwt", "cookie_session"], PRODUCT, NO_TENANT),
    END_RULE: (exactly(f"{TENANTS}/{SLUG}/end"), ["POST"], ["jwt", "cookie_session"], PRODUCT, PATH_TENANT),
    INVITATIONS_RULE: (exactly(f"{TENANTS}/{SLUG}/invitations"), ["GET", "POST"], ["jwt", "cookie_session"], PRODUCT, PATH_TENANT),
    CANCEL_RULE: (exactly(f"{TENANTS}/{SLUG}/invitations/{UUID}/cancel"), ["POST"], ["jwt", "cookie_session"], PRODUCT, PATH_TENANT),
    INVITATION_RULE: (exactly(f"/v1/invitations/{UUID}"), ["GET"], ["cookie_session"], PRODUCT, NO_TENANT),
    ACCEPT_RULE: (exactly(f"/v1/invitations/{UUID}/accept"), ["POST"], ["cookie_session"], PRODUCT, NO_TENANT),
    CONSOLE_RULE: (exactly(f"{CONSOLE}{BELOW}"), ["GET", "HEAD", "POST"], ["cookie_session"], IDENTITY_PRODUCT, NO_TENANT),
}
RULES = SIGNED | set(OPEN) | set(IDENTITY_RULES)
SIGN_IN = "https://id.chug.gy/self-service/login/browser"
RETURN_ELSEWHERE = f"{SIGN_IN}?return_to={urllib.parse.quote(OTHER_PRODUCT + '/', safe='')}"
CONSOLE_SIGN_IN = f"{SIGN_IN}?return_to={urllib.parse.quote(IDENTITY_PRODUCT + CONSOLE, safe='')}"
# How each of identity.chug.gy's rules refuses: in JSON, but the console's,
# which sends a browser that is not signed in to sign in.
IN_JSON = [{"handler": "json"}]
TO_SIGN_IN = [{"handler": "redirect", "config": {
    "to": CONSOLE_SIGN_IN, "when": [{"error": ["unauthorized"], "request": {"header": {"accept": ["text/html"]}}}],
}}]
METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"]
PUBLIC_MEMBERS = {"kty", "kid", "use", "alg", "n", "e"}
PRIVATE_MEMBERS = {"d", "p", "q", "dp", "dq", "qi", "oth", "k"}
HYDRA_SET = "chuggy.door"
SESSION_COOKIE = "ory_kratos_session"
TRAEFIK = {
    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
    "podSelector": {"matchLabels": {"app.kubernetes.io/name": "traefik"}},
}
# The orchestrator's pods, which read the identity service's stream of events;
# tests/aks-identity.py holds that these labels are theirs.
ORCHESTRATOR = [
    {
        "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "chug"}},
        "podSelector": {"matchLabels": {"app": app}},
    }
    for app in ("chug-api", "chug-effects")
]
KUBE_DNS = {
    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
    "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
}
POD_KINDS = {"Pod", "Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "Job", "CronJob"}
MIDDLEWARE = ("Middleware", "chug", "door")
IDENTITY_MIDDLEWARE = ("Middleware", "identity", "door")
FORWARD_AUTH = {
    "address": "http://door.door.svc.cluster.local:4456/decisions",
    "trustForwardHeader": False,
    "authResponseHeaders": ["Authorization", "Cookie"],
}
MIDDLEWARES = "traefik.ingress.kubernetes.io/router.middlewares"
REFERENCE = "chug-door@kubernetescrd"
IDENTITY_REFERENCE = "identity-door@kubernetescrd"
# What answers an invitation's mailed link before the door does.
INVITATION_MIDDLEWARE = ("Middleware", "chug", "invitation")
INVITATION_REFERENCE = "chug-invitation@kubernetescrd"
# What the console's page may ask of identity.chug.gy and read of its answers.
ORIGIN_MIDDLEWARE = ("Middleware", "identity", "console-origin")
ORIGIN_REFERENCE = "identity-console-origin@kubernetescrd"
ORIGIN_HEADERS = {
    "accessControlAllowOriginList": [PRODUCT],
    "accessControlAllowCredentials": True,
    "accessControlAllowMethods": ["GET", "POST"],
    "accessControlAllowHeaders": ["Content-Type"],
    "addVaryHeader": True,
}
# Each host behind the door: its Middleware, how an Ingress names that, and
# all an Ingress of its own names, in order, by the paths it serves: the
# longest here that is the path or above it.
BEHIND = {
    HOST: (MIDDLEWARE, REFERENCE, {"/": f"{INVITATION_REFERENCE},{REFERENCE}"}),
    IDENTITY_HOST: (IDENTITY_MIDDLEWARE, IDENTITY_REFERENCE, {"/": f"{ORIGIN_REFERENCE},{IDENTITY_REFERENCE}", CONSOLE: IDENTITY_REFERENCE}),
}
ROUTES = {"Ingress", "IngressRoute", "IngressRouteTCP", "HTTPRoute", "Middleware"}

failures = []


def stop(message):
    print("\n".join(failures + [message]), file=sys.stderr)
    raise SystemExit(1)


def name(document):
    metadata = document.get("metadata") or {}
    return f"{document.get('kind')} {metadata.get('namespace')}/{metadata.get('name')}"


# --- the render -------------------------------------------------------------

_spec = importlib.util.spec_from_file_location("aks_release_layer", ROOT / "tests" / "aks-release-layer.py")
release_layer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_layer)

flux = subprocess.run(
    ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(AKS / "flux")],
    capture_output=True,
    text=True,
)
if flux.returncode != 0:
    stop(f"cluster/aks/flux does not render: {flux.stderr.strip()}")
LAYERS = [d for d in yaml.safe_load_all(flux.stdout) if d and d.get("kind") == "Kustomization"]
RENDER = {"layers": LAYERS, "rendered": {}}
for layer in LAYERS:
    try:
        RENDER["rendered"][layer["metadata"]["name"]] = release_layer.render(ROOT, layer)
    except release_layer.Unrenderable as error:
        stop(str(error))
GTR_HYDRA = yaml.safe_load((ROOT / "cluster" / "apps" / "ory" / "hydra.yaml").read_text())


class View:
    """What the checks read of one render, the real one or a broken copy."""

    def __init__(self, render):
        self.layers = {d["metadata"]["name"]: d for d in render["layers"]}
        self.rendered = render["rendered"]
        self.everything = [d for documents in self.rendered.values() for d in documents]

    def of(self, kind, namespace=None):
        return [
            d
            for d in self.everything
            if d.get("kind") == kind and (namespace is None or (d.get("metadata") or {}).get("namespace") == namespace)
        ]

    def one(self, kind, namespace, wanted):
        found = [d for d in self.of(kind, namespace) if d["metadata"]["name"] == wanted]
        if len(found) != 1:
            raise Refused(f"the render holds {len(found)} {kind} {namespace}/{wanted}, not one")
        return found[0]


class Refused(Exception):
    pass


def dig(value, *path):
    for key in path:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def pod_of(document):
    if document.get("kind") == "CronJob":
        return dig(document, "spec", "jobTemplate", "spec", "template", "spec") or {}
    return dig(document, "spec", "template", "spec") or {}


def labels_of(document):
    if document.get("kind") == "CronJob":
        return dig(document, "spec", "jobTemplate", "spec", "template", "metadata", "labels") or {}
    return dig(document, "spec", "template", "metadata", "labels") or {}


def selects(selector, labels):
    """Whether a label selector, matchLabels and matchExpressions, selects."""
    if selector is None:
        return False
    for key, value in (selector.get("matchLabels") or {}).items():
        if labels.get(key) != value:
            return False
    for expression in selector.get("matchExpressions") or []:
        key, operator, values = expression["key"], expression["operator"], expression.get("values") or []
        if operator == "In" and labels.get(key) not in values:
            return False
        if operator == "NotIn" and labels.get(key) in values:
            return False
        if operator == "Exists" and key not in labels:
            return False
        if operator == "DoesNotExist" and key in labels:
            return False
    return True


def source(pod, container, path):
    """The volume and the path within it a container reads `path` from, by
    its deepest mount."""
    volumes = {v["name"]: v for v in pod.get("volumes") or []}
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


def configmap_file(view, namespace, pod, container, path):
    """The text a container reads at `path` from a generated ConfigMap."""
    volume, relative = source(pod, container, path)
    held = dig(volume, "configMap", "name")
    if not held or not re.fullmatch(r".+-[a-z0-9]{10}", held):
        raise Refused(f"container {container['name']} reads {path} from {volume}, not a ConfigMap generated from its content")
    text = (view.one("ConfigMap", namespace, held).get("data") or {}).get(relative)
    if text is None:
        raise Refused(f"ConfigMap {namespace}/{held} holds no {relative}, which {container['name']} reads as {path}")
    return text


def secret_file(pod, container, path):
    """(Secret, key) a container reads at `path`."""
    volume, relative = source(pod, container, path)
    secret = (volume or {}).get("secret")
    if not secret:
        return None
    for item in secret.get("items") or []:
        if item.get("path") == relative:
            return secret.get("secretName"), item.get("key")
    return (secret.get("secretName"), relative) if not secret.get("items") else None


def service_at(view, url):
    """The Service an in-cluster URL names, its port's target, and the pods
    it selects: (Service, pod port, [(namespace, pod labels)])."""
    parsed = urllib.parse.urlsplit(url)
    match = re.fullmatch(r"([a-z0-9-]+)\.([a-z0-9-]+)\.svc\.cluster\.local", parsed.hostname or "")
    if parsed.scheme != "http" or not match or not parsed.port:
        raise Refused(f"{url} is not a Service's in-cluster address with its port")
    service = view.one("Service", match.group(2), match.group(1))
    ports = [p for p in dig(service, "spec", "ports") or [] if p.get("port") == parsed.port]
    if len(ports) != 1:
        raise Refused(f"{name(service)} serves no port {parsed.port}")
    target = ports[0].get("targetPort", parsed.port)
    selector = {"matchLabels": dig(service, "spec", "selector") or {}}
    pods = []
    for workload in view.of("Deployment", match.group(2)):
        labels = labels_of(workload)
        if not dig(service, "spec", "selector") or not selects(selector, labels):
            continue
        for container in pod_of(workload).get("containers") or []:
            for port in container.get("ports") or []:
                if target in (port.get("name"), port.get("containerPort")):
                    pods.append((match.group(2), labels, port["containerPort"]))
    numbers = {p for _, _, p in pods}
    if not pods or len(numbers) != 1:
        raise Refused(f"{url} reaches the pods {pods}, not pods serving one port")
    return service, numbers.pop(), [(n, l) for n, l, _ in pods]


def peer_matches(peer, namespace, labels, own_namespace):
    if set(peer) - {"namespaceSelector", "podSelector"}:
        return False
    if "namespaceSelector" in peer:
        if not selects(peer["namespaceSelector"], {"kubernetes.io/metadata.name": namespace}):
            return False
    elif namespace != own_namespace:
        return False
    return "podSelector" not in peer or selects(peer["podSelector"], labels)


def port_matches(ports, port, protocol="TCP"):
    return not ports or any(
        p.get("protocol", "TCP") == protocol and p.get("port") in (None, port) and "endPort" not in p for p in ports
    )


def admitted(view, namespace, labels, peer_namespace, peer_labels, port, direction):
    """Whether the policies of `namespace` let a pod there with `labels` take
    traffic from (Ingress) or send it to (Egress) a pod at `port`."""
    chosen = [
        p
        for p in view.of("NetworkPolicy", namespace)
        if selects(p["spec"].get("podSelector"), labels)
        and direction in (p["spec"].get("policyTypes") or (["Ingress"] + (["Egress"] if "egress" in p["spec"] else [])))
    ]
    if not chosen:
        return True
    key, side = ("ingress", "from") if direction == "Ingress" else ("egress", "to")
    for policy in chosen:
        for rule in policy["spec"].get(key) or []:
            peers = rule.get(side)
            if port_matches(rule.get("ports"), port) and (
                not peers or any(peer_matches(p, peer_namespace, peer_labels, namespace) for p in peers)
            ):
                return True
    return False


# --- what the door reads ----------------------------------------------------


def door(view):
    workloads = sorted(name(d) for d in view.everything if d.get("kind") in POD_KINDS and d["metadata"].get("namespace") == NAMESPACE)
    if workloads != [f"Deployment {NAMESPACE}/{DEPLOYMENT}"]:
        raise Refused(f"{NAMESPACE} runs {workloads}, not the Deployment {DEPLOYMENT} alone")
    deployment = view.one("Deployment", NAMESPACE, DEPLOYMENT)
    pod = pod_of(deployment)
    containers = pod.get("containers") or []
    if len(containers) != 1 or pod.get("initContainers"):
        raise Refused(f"{DEPLOYMENT} runs {[c['name'] for c in containers]} and init containers {pod.get('initContainers')}, not one container")
    return deployment, pod, containers[0]


def configuration(view):
    """(config, its text, rules, their text) as the door's mounts resolve them."""
    _, pod, container = door(view)
    args = container.get("args") or []
    if args[:2] != ["serve", "--config"] or len(args) not in (3, 4) or args[3:] not in ([], ["--sqa-opt-out"]):
        raise Refused(f"the door runs {args}, not serve --config <file>")
    if container.get("command"):
        raise Refused("the door replaces the image's entrypoint")
    text = configmap_file(view, NAMESPACE, pod, container, args[2])
    config = yaml.safe_load(text)
    repositories = dig(config, "access_rules", "repositories")
    if not isinstance(repositories, list) or len(repositories) != 1 or not str(repositories[0]).startswith("file://"):
        raise Refused(f"the door reads its rules from {repositories}, not one file")
    rules_text = configmap_file(view, NAMESPACE, pod, container, repositories[0][len("file://"):])
    return config, text, json.loads(rules_text), rules_text


def ports_of(container):
    return {p.get("name"): p.get("containerPort") for p in container.get("ports") or []}


def handlers(config, kind):
    return {key for key, value in (config.get(kind) or {}).items() if (value or {}).get("enabled")}


def public_template(view):
    """The template data that writes `door-public-keys` in `ory`."""
    found = []
    for document in view.of("ClusterExternalSecret"):
        external = document["spec"].get("externalSecretSpec") or {}
        if dig(external, "target", "name") == PUBLIC_SECRET:
            found.append((document, external))
    if len(found) != 1:
        raise Refused(f"{len(found)} ClusterExternalSecrets write {PUBLIC_SECRET}, not one")
    return found[0]


# --- the checks over the render ---------------------------------------------


def check_layer(view):
    out = []
    layer = view.layers.get(LAYER)
    if layer is None:
        return [f"cluster/aks/flux declares no layer {LAYER}"]
    spec = layer.get("spec") or {}
    if spec.get("path") != LAYER_PATH or spec.get("sourceRef") != release_layer.FABRIC:
        out.append(f"the layer {LAYER} applies {spec.get('sourceRef')} at {spec.get('path')}, not fabric at {LAYER_PATH}")
    if (spec.get("postBuild") or {}).get("substituteFrom") != [{"kind": "ConfigMap", "name": "azure-settings"}]:
        out.append(f"the layer {LAYER} does not substitute from azure-settings alone")
    if spec.get("dependsOn"):
        out.append(f"the layer {LAYER} waits on {spec['dependsOn']}; what it reads it waits on by being retried")
    if spec.get("force") is not True:
        out.append(f"the layer {LAYER} is not forced, so a change to its Job is refused and never runs")
    outside = set()
    for document in view.rendered.get(LAYER, []):
        metadata = document.get("metadata") or {}
        if document.get("kind") == "Namespace":
            if metadata["name"] != NAMESPACE:
                out.append(f"the layer makes the namespace {metadata['name']}, not {NAMESPACE} alone")
            elif dig(metadata, "labels", "pod-security.kubernetes.io/enforce") != "restricted":
                out.append(f"{NAMESPACE} does not enforce the restricted pod security standard")
        elif metadata.get("namespace") != NAMESPACE:
            outside.add((document.get("kind"), metadata.get("namespace"), re.sub(r"-[a-z0-9]{10}$", "", metadata.get("name", ""))))
    if outside != {("Job", "ory", JOB), ("ConfigMap", "ory", JOB_CONFIGMAP)}:
        out.append(f"the layer renders {sorted(outside)} outside {NAMESPACE}, not its Job and its script in ory alone")
    if not any(d.get("kind") == "Namespace" for d in view.rendered.get(LAYER, [])):
        out.append(f"the layer makes no namespace {NAMESPACE}")
    return out


def check_deployment(view):
    out = []
    deployment, pod, container = door(view)
    spec, labels = deployment["spec"], labels_of(deployment)
    if not IMAGE.fullmatch(str(container.get("image"))):
        out.append(f"the door runs {container.get('image')}, not oryd/oathkeeper:v26.2.0 by digest")
    if spec.get("replicas") != 2:
        out.append(f"the door runs {spec.get('replicas')} replicas, not two")
    strategy = spec.get("strategy") or {}
    if strategy.get("type", "RollingUpdate") != "RollingUpdate" or dig(strategy, "rollingUpdate", "maxUnavailable") not in (0, "0%"):
        out.append(f"the door rolls by {strategy}, not with none unavailable")
    if not any(
        c.get("topologyKey") == "topology.kubernetes.io/zone"
        and c.get("whenUnsatisfiable") == "DoNotSchedule"
        and c.get("maxSkew") == 1
        and dig(c, "labelSelector", "matchLabels")
        and selects(c.get("labelSelector"), labels)
        for c in pod.get("topologySpreadConstraints") or []
    ):
        out.append("the door's pods are not required one to a zone")
    budgets = [b for b in view.of("PodDisruptionBudget", NAMESPACE) if dig(b, "spec", "selector", "matchLabels") and selects(b["spec"]["selector"], labels)]
    if [dig(b, "spec", "minAvailable") for b in budgets] != [1]:
        out.append(f"the door's pods are kept by {[name(b) for b in budgets]}, not one budget keeping one")
    if pod.get("priorityClassName") != "chuggy-serving":
        out.append(f"the door is ranked by {pod.get('priorityClassName')}, not chuggy-serving")
    if pod.get("automountServiceAccountToken") is not False:
        out.append("the door's pod mounts an API token")
    for account in view.of("ServiceAccount", NAMESPACE):
        if account.get("automountServiceAccountToken") is not False:
            out.append(f"{name(account)} mounts an API token")
    if dig(pod, "securityContext", "runAsNonRoot") is not True:
        out.append("the door's pod may run as root")
    context = container.get("securityContext") or {}
    if (
        context.get("readOnlyRootFilesystem") is not True
        or context.get("allowPrivilegeEscalation") is not False
        or dig(context, "capabilities", "drop") != ["ALL"]
        or dig(context, "capabilities", "add")
    ):
        out.append(f"the door runs with {context}, not read-only, unescalated and without capabilities")
    resources = container.get("resources") or {}
    if not {"cpu", "memory"} <= set(resources.get("requests") or {}) or "memory" not in (resources.get("limits") or {}):
        out.append(f"the door requests {resources}, not CPU and memory with a memory limit")
    return out


def check_serving(view):
    out = []
    _, pod, container = door(view)
    config = configuration(view)[0]
    api, proxy = dig(config, "serve", "api", "port"), dig(config, "serve", "proxy", "port")
    ports = ports_of(container)
    if set(ports.values()) != {api}:
        out.append(f"the door declares the ports {sorted(ports.values())}, not its API port {api} alone")
    for kind, path in (("startupProbe", "/health/alive"), ("livenessProbe", "/health/alive"), ("readinessProbe", "/health/ready")):
        got = dig(container, kind, "httpGet") or {}
        if (got.get("path"), ports.get(got.get("port"), got.get("port"))) != (path, api):
            out.append(f"the door's {kind} asks {got}, not {path} on {api}")
    labels = labels_of(door(view)[0])
    services = view.of("Service", NAMESPACE)
    if [s["metadata"]["name"] for s in services] != [DEPLOYMENT]:
        out.append(f"{NAMESPACE}'s Services are {[s['metadata']['name'] for s in services]}, not {DEPLOYMENT} alone")
    for service in view.of("Service"):
        sspec = service.get("spec") or {}
        if not sspec.get("selector") or not selects({"matchLabels": sspec["selector"]}, labels):
            continue
        if service["metadata"].get("namespace") != NAMESPACE:
            continue
        targets = [ports.get(p.get("targetPort", p.get("port")), p.get("targetPort", p.get("port"))) for p in sspec.get("ports") or []]
        if sspec.get("type", "ClusterIP") != "ClusterIP" or [p.get("port") for p in sspec.get("ports") or []] != [api] or targets != [api]:
            out.append(f"{name(service)} serves {sspec.get('ports')} as {sspec.get('type', 'ClusterIP')}, not ClusterIP on {api} alone")
        if proxy in targets:
            out.append(f"{name(service)} reaches the proxy port {proxy}")
    for document in view.everything:
        if document.get("kind") not in ROUTES:
            continue
        if (document["kind"], document["metadata"].get("namespace"), document["metadata"]["name"]) in (MIDDLEWARE, IDENTITY_MIDDLEWARE):
            continue
        text = json.dumps(document.get("spec"))
        if document["metadata"].get("namespace") == NAMESPACE or re.search(r"door\.door|\"door\"", text):
            out.append(f"{name(document)} routes to the door")
    return out


def covers(host, wanted):
    """Whether an Ingress rule's host takes requests for `wanted`."""
    return not host or host == wanted or (host.startswith("*.") and wanted.split(".", 1)[1] == host[2:])


def check_route(view):
    return [f for host, behind in BEHIND.items() for f in route_of(view, host, *behind)]


def group(path, named):
    """The longest of `named`'s paths that is `path` or above it."""
    return max((p for p in named if p == "/" or path == p or path.startswith(p + "/")), key=len)


def route_of(view, wanted, middleware, reference, named):
    out = []
    middleware = view.one(*middleware)
    if middleware.get("apiVersion") != "traefik.io/v1alpha1" or middleware.get("spec") != {"forwardAuth": FORWARD_AUTH}:
        out.append(f"{name(middleware)} is {middleware.get('apiVersion')} {middleware.get('spec')}, not a forwardAuth of {FORWARD_AUTH}")
    service, port, _ = service_at(view, FORWARD_AUTH["address"])
    api = dig(configuration(view)[0], "serve", "api", "port")
    if (service["metadata"]["namespace"], port) != (NAMESPACE, api):
        out.append(f"{name(middleware)} asks {name(service)} on {port}, not the door's API port {api}")
    serving = set()
    for ingress in view.of("Ingress"):
        spec = ingress.get("spec") or {}
        hosts = [r.get("host") for r in spec.get("rules") or []] + ([None] if "defaultBackend" in spec else [])
        asked = dig(ingress, "metadata", "annotations", MIDDLEWARES)
        if any(covers(h, wanted) for h in hosts):
            if hosts != [wanted]:
                out.append(f"{name(ingress)} serves {hosts}, and {wanted} is served alone")
            for path in [p.get("path") or "/" for r in spec.get("rules") or [] for p in dig(r, "http", "paths") or [{}]] or ["/"]:
                under = group(path, named)
                serving.add(under)
                if asked != named[under]:
                    out.append(f"{name(ingress)} serves {wanted}{path} through {asked}, not {named[under]} alone")
        elif reference in str(asked) and not set(hosts) <= {h for h, (_, r, _) in BEHIND.items() if r == reference}:
            out.append(f"{name(ingress)} puts {hosts} to the door by {reference}, which is {wanted}'s alone")
    for under in sorted(set(named) - serving):
        out.append(f"no Ingress serves what is under {wanted}{under}")
    for document in view.everything:
        if (document.get("kind"), (document.get("metadata") or {}).get("namespace"), (document.get("metadata") or {}).get("name")) in (ORIGIN_MIDDLEWARE, INVITATION_MIDDLEWARE):
            continue
        if document.get("kind") in (ROUTES | {"HelmRelease"}) - {"Ingress"} and wanted in json.dumps(document.get("spec")):
            out.append(f"{name(document)} names {wanted}, which an Ingress alone serves")
    return out


def check_invitation(view):
    middleware = view.one(*INVITATION_MIDDLEWARE)
    if middleware.get("apiVersion") != "traefik.io/v1alpha1" or set(middleware.get("spec") or {}) != {"redirectRegex"}:
        return [f"{name(middleware)} is {middleware.get('apiVersion')} {middleware.get('spec')}, not a redirectRegex alone"]
    return []


def check_origin(view):
    middleware = view.one(*ORIGIN_MIDDLEWARE)
    if middleware.get("apiVersion") != "traefik.io/v1alpha1" or middleware.get("spec") != {"headers": ORIGIN_HEADERS}:
        return [f"{name(middleware)} is {middleware.get('apiVersion')} {middleware.get('spec')}, not headers of {ORIGIN_HEADERS}"]
    return []


def check_configuration(view):
    out = []
    _, pod, container = door(view)
    config, _, _, _ = configuration(view)
    if dig(config, "access_rules", "matching_strategy") != "regexp":
        out.append("the rules are not matched as regular expressions, which they are written as")
    for kind, wanted in (
        ("authenticators", {"noop", "jwt", "cookie_session"}),
        ("authorizers", {"allow", "remote_json"}),
        ("mutators", {"noop", "id_token"}),
    ):
        if handlers(config, kind) != wanted:
            out.append(f"the door enables the {kind} {sorted(handlers(config, kind))}, not {sorted(wanted)}")
    if handlers(config, "mutators") & {"hydrator"} or "hydrator" in (config.get("mutators") or {}):
        out.append("the door configures a hydrator, whose refusals come out as 500")
    session = dig(config, "authenticators", "cookie_session", "config") or {}
    if (session.get("only"), session.get("force_method"), session.get("subject_from")) != ([SESSION_COOKIE], "GET", "identity.id"):
        out.append(f"cookie_session asks with {session.get('only')} by {session.get('force_method')}, not {SESSION_COOKIE} alone by GET")
    try:
        service, _, _ = service_at(view, session.get("check_session_url", ""))
        if (service["metadata"]["namespace"], service["metadata"]["name"]) != ("ory", "kratos-public"):
            out.append(f"cookie_session asks {name(service)}, not Kratos's public Service")
    except Refused as error:
        out.append(f"cookie_session: {error}")
    bearer = dig(config, "authenticators", "jwt", "config") or {}
    if (bearer.get("trusted_issuers"), bearer.get("target_audience"), bearer.get("allowed_algorithms")) != ([ISSUER], [DOOR_AUDIENCE], ["RS256"]):
        out.append(f"jwt takes {bearer.get('allowed_algorithms')} from {bearer.get('trusted_issuers')} for {bearer.get('target_audience')}, not RS256 from {ISSUER} for {DOOR_AUDIENCE} alone")
    if bearer.get("required_scope") or bearer.get("scope_strategy") or bearer.get("token_from"):
        out.append(f"jwt is configured beyond its keys, issuer and audience: {sorted(bearer)}")
    keys = bearer.get("jwks_urls") or []
    try:
        if len(keys) != 1 or urllib.parse.urlsplit(keys[0]).path != "/.well-known/jwks.json":
            raise Refused(f"its keys are {keys}, not one Hydra's /.well-known/jwks.json")
        service, _, _ = service_at(view, keys[0])
        if (service["metadata"]["namespace"], service["metadata"]["name"]) != ("ory", "hydra-public"):
            out.append(f"jwt reads its keys at {name(service)}, not Hydra's public Service")
    except Refused as error:
        out.append(f"jwt: {error}")
    remote = dig(config, "authorizers", "remote_json", "config") or {}
    try:
        service, _, _ = service_at(view, remote.get("remote", ""))
        if (service["metadata"]["namespace"], service["metadata"]["name"]) != ("identity", "identity"):
            out.append(f"remote_json asks {name(service)}, not the identity service")
    except Refused as error:
        out.append(f"remote_json: {error}")
    token = dig(config, "mutators", "id_token", "config") or {}
    if (token.get("issuer_url"), token.get("ttl")) != (ISSUER, "5m"):
        out.append(f"the token is {token.get('issuer_url')}'s for {token.get('ttl')}, not {ISSUER}'s for 5m")
    jwks = str(token.get("jwks_url", ""))
    if not jwks.startswith("file://") or secret_file(pod, container, jwks[len("file://"):]) != (KEYS_SECRET, KEYS_KEY):
        out.append(f"the door signs with {jwks}, not the file {KEYS_SECRET}'s {KEYS_KEY} is mounted at")
    for volume in pod.get("volumes") or []:
        for mount in container.get("volumeMounts") or []:
            if mount["name"] == volume["name"] and dig(volume, "secret", "secretName") == KEYS_SECRET and mount.get("subPath"):
                out.append("the door mounts its keys by subPath, which a new set never reaches")
    to = urllib.parse.urlsplit(str(dig(config, "errors", "handlers", "redirect", "config", "to") or ""))
    back = urllib.parse.parse_qs(to.query).get("return_to", [""])[0]
    kratos = {
        e["name"]: e.get("value")
        for c in pod_of(view.one("Deployment", "ory", "kratos")).get("containers") or []
        for e in c.get("env") or []
    }
    allowed = json.loads(kratos.get("SELFSERVICE_ALLOWED_RETURN_URLS") or "[]")
    if (to.scheme, to.netloc, to.path) != ("https", "id.chug.gy", "/self-service/login/browser") or back != PRODUCT + "/":
        out.append(f"a sign-in the door starts is {to.geturl()}, not id.chug.gy's back to {PRODUCT}/")
    for product in (PRODUCT, IDENTITY_PRODUCT):
        if product not in allowed:
            out.append(f"Kratos allows the return addresses {allowed}, not {product}")
    return out


def check_rules(view):
    out = []
    config, _, rules, _ = configuration(view)
    ids = [r.get("id") for r in rules]
    if sorted(ids) != sorted(RULES):
        out.append(f"the rules are {ids}, not {sorted(RULES)}")
    for rule in rules:
        url = dig(rule, "match", "url") or ""
        if "verifiable_addresses" in json.dumps(rule.get("mutators")) and rule.get("id") not in INVITED:
            out.append(f"rule {rule.get('id')} signs which addresses a person proved, which {sorted(INVITED)} do alone")
        if rule.get("id") in IDENTITY_RULES:
            out += identity_rule(rule, url)
            continue
        if not url.startswith(f"http<s?>://{HOST}/"):
            out.append(f"rule {rule.get('id')} matches {url}, not {HOST} alone")
        if rule.get("id") in OPEN:
            if not set(dig(rule, "match", "methods") or []) <= set(OPEN[rule["id"]]):
                out.append(f"{rule['id']} answers {dig(rule, 'match', 'methods')}, not {OPEN[rule['id']]} alone")
            continue
        if [a.get("handler") for a in rule.get("authenticators") or []] != ["jwt", "cookie_session"]:
            out.append(f"rule {rule.get('id')} authenticates by {rule.get('authenticators')}, not Hydra's token and then a session")
        if dig(rule, "authorizer", "handler") != "remote_json":
            out.append(f"rule {rule.get('id')} authorizes by {rule.get('authorizer')}, not by asking the identity service")
        payload = str(dig(rule, "authorizer", "config", "payload"))
        if f'"product":"{PRODUCT}"' not in payload:
            out.append(f"rule {rule.get('id')} asks the identity service of {payload}, not of {PRODUCT}")
        mutators = rule.get("mutators") or []
        claims = str(dig(mutators[0], "config", "claims")) if mutators else ""
        if [m.get("handler") for m in mutators] != ["id_token"] or not claims.startswith(f'{{"aud":["{PRODUCT}"],'):
            out.append(f"rule {rule.get('id')} signs by {mutators}, not a token for {PRODUCT} alone")
        back = sign_in_return(config, rule)
        if back != PRODUCT + "/":
            out.append(f"rule {rule.get('id')} sends a browser to sign in returning to {back}, not {PRODUCT}/")
    return out


def sign_in_return(config, rule):
    """Where a sign-in a rule's redirect starts returns to: the rule's own
    address, or the configuration's."""
    errors = rule.get("errors") or []
    if [e.get("handler") for e in errors] != ["redirect"]:
        return None
    to = dig(errors[0], "config", "to") or dig(config, "errors", "handlers", "redirect", "config", "to") or ""
    split = urllib.parse.urlsplit(str(to))
    if f"{split.scheme}://{split.netloc}{split.path}" != SIGN_IN:
        return None
    return urllib.parse.parse_qs(split.query).get("return_to", [""])[0]


def identity_rule(rule, url):
    out = []
    what = rule["id"]
    urls, methods, authenticators, product, asked_of = IDENTITY_RULES[what]
    if not urls.fullmatch(url):
        out.append(f"{what} matches {url}, not {urls.pattern} at {IDENTITY_HOST} alone")
    if dig(rule, "match", "methods") != methods:
        out.append(f"{what} answers {dig(rule, 'match', 'methods')}, not {methods} alone")
    if rule.get("authenticators") != [{"handler": h} for h in authenticators]:
        out.append(f"{what} authenticates by {rule.get('authenticators')}, not {authenticators} alone")
    payload = str(dig(rule, "authorizer", "config", "payload"))
    if dig(rule, "authorizer", "handler") != "remote_json" or f'"product":"{product}"' not in payload:
        out.append(f"{what} authorizes by {rule.get('authorizer')}, not by asking the identity service of {product}")
    if asked_of and asked_of not in payload:
        out.append(f"{what} asks the identity service of {payload}, not of {asked_of}")
    mutators = rule.get("mutators") or []
    claims = str(dig(mutators[0], "config", "claims")) if mutators else ""
    signs = f'{{"aud":["{IDENTITY_PRODUCT}"],{ADDRESSES if what in INVITED else ""}{ANSWERED}'
    if [m.get("handler") for m in mutators] != ["id_token"] or claims != signs:
        out.append(f"{what} signs by {mutators}, not a token for {IDENTITY_PRODUCT} alone of {signs}")
    refuses = TO_SIGN_IN if what == CONSOLE_RULE else IN_JSON
    if rule.get("errors") != refuses:
        out.append(f"{what} refuses by {rule.get('errors')}, not by {refuses}")
    return out


def check_keys(view):
    out = []
    for document in view.of("ClusterExternalSecret") + view.of("ExternalSecret"):
        if document["kind"] == "ExternalSecret":
            external, namespaces = document["spec"], [document["metadata"].get("namespace")]
        else:
            external = document["spec"].get("externalSecretSpec") or {}
            namespaces = [dig(s, "matchLabels", "kubernetes.io/metadata.name") for s in document["spec"].get("namespaceSelectors") or []]
        remotes = {dig(e, "remoteRef", "key") for e in external.get("data") or []}
        if VAULT not in remotes:
            continue
        target = dig(external, "target", "name")
        template = dig(external, "target", "template")
        if (namespaces, target, template) == ([NAMESPACE], KEYS_SECRET, None):
            continue
        if namespaces == ["ory"] and target == PUBLIC_SECRET and dig(template, "mergePolicy") == "Replace":
            if set(dig(template, "data") or {}) != {PUBLIC_KEY}:
                out.append(f"{name(document)} writes {sorted(dig(template, 'data') or {})}, not {PUBLIC_KEY} alone")
            continue
        out.append(f"{name(document)} maps {VAULT} into {namespaces} as {target}, neither whole into {NAMESPACE} nor through the public template into ory")
    try:
        _, external = public_template(view)
        text = dig(external, "target", "template", "data", PUBLIC_KEY) or ""
        picked = re.findall(r'pick \.((?: "[^"]+")+)', text)
        if not picked:
            out.append(f"{PUBLIC_SECRET}'s template picks no members")
        for members in picked:
            named = set(re.findall(r'"([^"]+)"', members))
            if not named <= PUBLIC_MEMBERS:
                out.append(f"{PUBLIC_SECRET}'s template picks {sorted(named - PUBLIC_MEMBERS)}, which are private")
        if re.search(r"\bomit\b", text):
            out.append(f"{PUBLIC_SECRET}'s template omits members rather than picking them")
    except Refused as error:
        out.append(str(error))
    for document in view.everything:
        if document.get("kind") not in POD_KINDS:
            continue
        for volume in pod_of(document).get("volumes") or []:
            if dig(volume, "secret", "secretName") == KEYS_SECRET and document["metadata"].get("namespace") != NAMESPACE:
                out.append(f"{name(document)} mounts {KEYS_SECRET}")
    return out


def check_publication(view):
    out = []
    job = view.one("Job", "ory", JOB)
    pod = pod_of(job)
    containers = pod.get("containers") or []
    if len(containers) != 1:
        return [f"the Job runs {len(containers)} containers, not one"]
    (container,) = containers
    command = (container.get("command") or []) + (container.get("args") or [])
    if len(command) != 6 or command[:2] != ["python3", "-I"]:
        return [f"the Job runs {command}, not python3 -I <script> <keys> <admin> <public>"]
    script, keys, admin, public = command[2:]
    script_text = configmap_file(view, "ory", pod, container, script)
    if script_text != (AKS / "door" / "publish-keys.py").read_text():
        out.append("the Job runs a script that is not cluster/aks/door/publish-keys.py")
    if secret_file(pod, container, keys) != (PUBLIC_SECRET, PUBLIC_KEY):
        out.append(f"the Job publishes {secret_file(pod, container, keys)}, not {PUBLIC_SECRET}'s {PUBLIC_KEY}")
    for volume in pod.get("volumes") or []:
        if dig(volume, "secret", "secretName") not in (None, PUBLIC_SECRET):
            out.append(f"the Job mounts {dig(volume, 'secret', 'secretName')}")
    for url, wanted in ((admin, "hydra-admin"), (public, "hydra-public")):
        try:
            service, port, pods = service_at(view, url)
            if (service["metadata"]["namespace"], service["metadata"]["name"]) != ("ory", wanted):
                out.append(f"the Job asks {name(service)} at {url}, not {wanted}")
            elif not all(admitted(view, n, l, "ory", labels_of(job), port, "Ingress") for n, l in pods):
                out.append(f"ory's policies do not admit the Job to {wanted}'s pods on {port}")
        except Refused as error:
            out.append(f"the Job: {error}")
    if pod.get("automountServiceAccountToken") is not False or not re.search(r"@sha256:[0-9a-f]{64}$", str(container.get("image"))):
        out.append("the Job mounts an API token, or runs an image not named by digest")
    hydra = {
        e["name"]: e.get("value")
        for c in pod_of(view.one("Deployment", "ory", "hydra")).get("containers") or []
        if c["name"] == "hydra"
        for e in c.get("env") or []
    }
    gtr_sets = dig(GTR_HYDRA, "webfinger", "jwks", "broadcast_keys")
    if gtr_sets != ["hydra.openid.id-token", "hydra.jwt.access-token"]:
        out.append(f"gtr's Hydra broadcasts {gtr_sets}, not its own two sets")
    told = json.loads(hydra.get("WEBFINGER_JWKS_BROADCAST_KEYS") or "null")
    if told != (gtr_sets or []) + [HYDRA_SET]:
        out.append(f"Hydra on AKS broadcasts {told}, not gtr's sets and {HYDRA_SET}")
    return out


def check_network(view):
    out = []
    deployment, _, container = door(view)
    labels = labels_of(deployment)
    config = configuration(view)[0]
    api, proxy = dig(config, "serve", "api", "port"), dig(config, "serve", "proxy", "port")
    policies = view.of("NetworkPolicy", NAMESPACE)
    if not any(p["spec"].get("podSelector") == {} and {"Ingress", "Egress"} <= set(p["spec"].get("policyTypes") or []) for p in policies):
        out.append(f"no policy in {NAMESPACE} isolates every pod there both ways")
    wanted_out = [KUBE_DNS]
    reached = {}
    for what, url in (
        ("Hydra", (dig(config, "authenticators", "jwt", "config", "jwks_urls") or [""])[0]),
        ("Kratos", dig(config, "authenticators", "cookie_session", "config", "check_session_url")),
        ("the identity service", dig(config, "authorizers", "remote_json", "config", "remote")),
    ):
        try:
            _, port, pods = service_at(view, url or "")
            reached[what] = (port, pods)
        except Refused as error:
            out.append(f"{what}: {error}")
    for policy in policies:
        for rule in policy["spec"].get("ingress") or []:
            if rule != {"from": [TRAEFIK], "ports": [{"protocol": "TCP", "port": api}]}:
                out.append(f"{name(policy)} admits {rule}, not Traefik to {api} alone")
        for rule in policy["spec"].get("egress") or []:
            ports = {(p.get("protocol", "TCP"), p.get("port")) for p in rule.get("ports") or []}
            peers = rule.get("to") or []
            if peers == [KUBE_DNS] and ports <= {("UDP", 53), ("TCP", 53)} and ports:
                continue
            fits = [
                what
                for what, (port, pods) in reached.items()
                if ports == {("TCP", port)}
                and len(peers) == 1
                and set(peers[0]) == {"namespaceSelector", "podSelector"}
                and all(peer_matches(peers[0], n, l, NAMESPACE) for n, l in pods)
            ]
            if not fits:
                out.append(f"{name(policy)} lets out {rule}, which is neither the resolver, Hydra, Kratos nor the identity service")
    for what, (port, pods) in reached.items():
        for pod_namespace, pod_labels in pods:
            if not admitted(view, NAMESPACE, labels, pod_namespace, pod_labels, port, "Egress"):
                out.append(f"the door's policies do not let it reach {what} on {port}")
            if not admitted(view, pod_namespace, pod_labels, NAMESPACE, labels, port, "Ingress"):
                out.append(f"{pod_namespace}'s policies do not admit the door to {what} on {port}")
    traefik = ("kube-system", {"app.kubernetes.io/name": "traefik", "app.kubernetes.io/instance": "traefik-kube-system"})
    if not admitted(view, NAMESPACE, labels, *traefik, api, "Ingress"):
        out.append(f"the door does not admit Traefik on {api}")
    for peer, port in ((traefik, proxy), (("chuggy", {"app": "chuggy-api"}), api), ((NAMESPACE, {"app": "other"}), api)):
        if admitted(view, NAMESPACE, labels, *peer, port, "Ingress"):
            out.append(f"the door admits {peer} on {port}")
    if "the identity service" in reached:
        port, pods = reached["the identity service"]
        for pod_namespace, pod_labels in pods:
            if not admitted(view, pod_namespace, pod_labels, *traefik, port, "Ingress"):
                out.append(f"the identity service does not admit Traefik on {port}")
            for peer in (("chuggy", {"app": "chuggy-api"}), (NAMESPACE, {"app": "other"}), ("ory", labels), ("kube-system", {"app": "other"}), ("chuggy", traefik[1]), ("chug", {"app": "chug-migrate"}), ("chuggy", {"app": "chug-api"})):
                if admitted(view, pod_namespace, pod_labels, *peer, port, "Ingress"):
                    out.append(f"the identity service admits {peer} on {port}, not the door's pods, Traefik's and the orchestrator's alone")
            for policy in view.of("NetworkPolicy", pod_namespace):
                for rule in policy["spec"].get("ingress") or []:
                    if rule in [{"from": peers, "ports": [{"protocol": "TCP", "port": port}]} for peers in ([TRAEFIK], ORCHESTRATOR)]:
                        continue
                    if not rule.get("from") or not all(peer_matches(p, NAMESPACE, labels, pod_namespace) for p in rule["from"]):
                        out.append(f"{name(policy)} admits {rule}, which is neither the door's pods, Traefik's nor the orchestrator's to {port} alone")
                    if not all(peer_matches(p, NAMESPACE, labels, pod_namespace) and dig(p, "podSelector", "matchLabels") for p in rule.get("from") or []):
                        out.append(f"{name(policy)} admits {rule}, not by the door's labels")
    return out


CHECKS = []


def broken(render, change):
    copied = copy.deepcopy(render)
    change(View(copied))
    return copied


def edit(view, kind, namespace, wanted, change):
    for document in view.everything:
        if document.get("kind") == kind and document["metadata"].get("namespace") == namespace and document["metadata"]["name"].startswith(wanted):
            change(document)
            return
    raise AssertionError(f"no {kind} {namespace}/{wanted} to break")


def door_pod(view):
    return pod_of(view.one("Deployment", NAMESPACE, DEPLOYMENT))


def edit_rules(change):
    def apply(view):
        def on(configmap):
            rules = json.loads(configmap["data"]["rules.json"])
            change(rules)
            configmap["data"]["rules.json"] = json.dumps(rules)
        edit(view, "ConfigMap", NAMESPACE, "door-config-", on)
    return apply


def edit_config(change):
    def apply(view):
        def on(configmap):
            config = yaml.safe_load(configmap["data"]["config.yaml"])
            change(config)
            configmap["data"]["config.yaml"] = yaml.safe_dump(config)
        edit(view, "ConfigMap", NAMESPACE, "door-config-", on)
    return apply


def set_env(deployment, variable, value):
    for container in pod_of(deployment)["containers"]:
        for entry in container.get("env") or []:
            if entry["name"] == variable:
                entry["value"] = value


def chug_annotations(view):
    return view.one("Ingress", "chug", "chug")["metadata"]["annotations"]


def identity_ingress(view):
    return view.one("Ingress", "identity", "identity")


def identity_annotations(view):
    return identity_ingress(view)["metadata"]["annotations"]


def on_rule(wanted, change):
    """`change` made to one rule of a list of rules."""
    return lambda rules: [change(r) for r in rules if r["id"] == wanted]


def on_identity(change):
    return on_rule(IDENTITY_RULE, change)


def on_tenants(change):
    return on_rule(TENANTS_RULE, change)


def on_end(change):
    return on_rule(END_RULE, change)


def on_console(change):
    return on_rule(CONSOLE_RULE, change)


def console_annotations(view):
    return view.one("Ingress", "identity", "identity-console")["metadata"]["annotations"]


def without(wanted):
    return lambda rules: rules.pop([r["id"] for r in rules].index(wanted))


def added(part, key, value):
    return lambda rule: (rule[part][key] if key else rule[part]).append(value)


def origin_headers(view):
    return view.one(*ORIGIN_MIDDLEWARE)["spec"]["headers"]


def retext(part, old, new):
    """A change of `old` to `new` in the text of a rule's `part`."""
    def change(rule):
        text = json.dumps(rule[part])
        if json.dumps(old)[1:-1] not in text:
            raise AssertionError(f"{old} is not in {part}")
        rule[part] = json.loads(text.replace(json.dumps(old)[1:-1], json.dumps(new)[1:-1]))
    return change


def forward_auth(view):
    return view.one(*MIDDLEWARE)["spec"]["forwardAuth"]


def add_ingress(namespace, host, service):
    """An Ingress of no annotation, in the `chug` layer's render."""
    backend = {"service": {"name": service, "port": {"name": "http"}}}
    return lambda view: view.rendered["chug"].append({
        "apiVersion": "networking.k8s.io/v1", "kind": "Ingress", "metadata": {"name": "other", "namespace": namespace},
        "spec": {"rules": [{"host": host, "http": {"paths": [{"path": "/", "pathType": "Prefix", "backend": backend}]}}]},
    })


def public_template_text(view):
    return public_template(view)[1]["target"]["template"]["data"]


CHECKS = [
    ("the layer", check_layer, "the layer not forced",
     lambda v: v.layers[LAYER]["spec"].pop("force")),
    ("the door's Deployment", check_deployment, "one replica",
     lambda v: v.one("Deployment", NAMESPACE, DEPLOYMENT)["spec"].update(replicas=1)),
    ("the door's Deployment", check_deployment, "no priority class",
     lambda v: door_pod(v).pop("priorityClassName")),
    ("the door's Deployment", check_deployment, "the image by tag alone",
     lambda v: door_pod(v)["containers"][0].update(image="oryd/oathkeeper:v26.2.0")),
    ("what the door serves", check_serving, "the Service serving the proxy port",
     lambda v: v.one("Service", NAMESPACE, DEPLOYMENT)["spec"]["ports"].append({"name": "proxy", "port": 4455, "targetPort": 4455})),
    ("what the door serves", check_serving, "an Ingress to the door",
     lambda v: v.rendered[LAYER].append({"kind": "Ingress", "metadata": {"name": "door", "namespace": NAMESPACE}, "spec": {}})),
    ("what the door serves", check_serving, "an Ingress in chug with the door as its backend",
     add_ingress("chug", "other.chug.gy", "door")),
    ("what the door serves", check_serving, "a second Middleware naming the door",
     lambda v: v.rendered["chug"].append(dict(copy.deepcopy(v.one(*MIDDLEWARE)), metadata={"name": "door-too", "namespace": "chug"}))),
    ("the route", check_route, "no Middleware",
     lambda v: v.rendered["chug"].remove(v.one(*MIDDLEWARE))),
    ("the route", check_route, "the annotation missing",
     lambda v: chug_annotations(v).pop(MIDDLEWARES)),
    ("the route", check_route, "the annotation's key misspelt",
     lambda v: chug_annotations(v).update({MIDDLEWARES[:-1]: chug_annotations(v).pop(MIDDLEWARES)})),
    ("the route", check_route, "the annotation's Middleware misspelt",
     lambda v: chug_annotations(v).update({MIDDLEWARES: "door@kubernetescrd"})),
    ("the route", check_route, "chug.chug.gy not put to the door",
     lambda v: chug_annotations(v).update({MIDDLEWARES: INVITATION_REFERENCE})),
    ("the route", check_route, "chug.chug.gy put to the door before the invitation's link",
     lambda v: chug_annotations(v).update({MIDDLEWARES: f"{REFERENCE},{INVITATION_REFERENCE}"})),
    ("the route", check_route, "the invitation's link left to the door",
     lambda v: chug_annotations(v).update({MIDDLEWARES: REFERENCE})),
    ("the invitation's link", check_invitation, "no Middleware",
     lambda v: v.rendered["chug"].remove(v.one(*INVITATION_MIDDLEWARE))),
    ("the invitation's link", check_invitation, "headers set beside the redirect",
     lambda v: v.one(*INVITATION_MIDDLEWARE)["spec"].update(headers={"accessControlAllowOriginList": ["*"]})),
    ("the route", check_route, "trustForwardHeader: true",
     lambda v: forward_auth(v).update(trustForwardHeader=True)),
    ("the route", check_route, "Authorization not passed on",
     lambda v: forward_auth(v).update(authResponseHeaders=["Cookie"])),
    ("the route", check_route, "Cookie not passed on",
     lambda v: forward_auth(v).update(authResponseHeaders=["Authorization"])),
    ("the route", check_route, "the door asked at another path",
     lambda v: forward_auth(v).update(address="http://door.door.svc.cluster.local:4456/health/alive")),
    ("the route", check_route, "a second Ingress serving chug.chug.gy, without the Middleware",
     add_ingress("chuggy", HOST, "chuggy-api")),
    ("the route", check_route, "a wildcard Ingress serving chug.chug.gy, without the Middleware",
     add_ingress("chuggy", "*.chug.gy", "chuggy-api")),
    ("the route", check_route, "chug.chug.gy served by no Ingress",
     lambda v: v.rendered["chug"].remove(v.one("Ingress", "chug", "chug"))),
    ("the route", check_route, "an IngressRoute for chug.chug.gy",
     lambda v: v.rendered["chug"].append({"kind": "IngressRoute", "metadata": {"name": "other", "namespace": "chug"}, "spec": {"routes": [{"match": f"Host(`{HOST}`)"}]}})),
    ("the route", check_route, "no Middleware in identity",
     lambda v: v.rendered["identity"].remove(v.one(*IDENTITY_MIDDLEWARE))),
    ("the route", check_route, "identity.chug.gy's annotation missing",
     lambda v: identity_annotations(v).pop(MIDDLEWARES)),
    ("the route", check_route, "identity.chug.gy put to the door by chug's Middleware",
     lambda v: identity_annotations(v).update({MIDDLEWARES: REFERENCE})),
    ("the route", check_route, "identity.chug.gy put to the door before the console's origin",
     lambda v: identity_annotations(v).update({MIDDLEWARES: f"{IDENTITY_REFERENCE},{ORIGIN_REFERENCE}"})),
    ("the route", check_route, "identity.chug.gy put to the door without the console's origin",
     lambda v: identity_annotations(v).update({MIDDLEWARES: IDENTITY_REFERENCE})),
    ("the route", check_route, "identity.chug.gy given the console's origin and not put to the door",
     lambda v: identity_annotations(v).update({MIDDLEWARES: ORIGIN_REFERENCE})),
    ("the route", check_route, "identity's Middleware trusting a client's forwarded headers",
     lambda v: v.one(*IDENTITY_MIDDLEWARE)["spec"]["forwardAuth"].update(trustForwardHeader=True)),
    ("the route", check_route, "a second Ingress serving identity.chug.gy, without the Middleware",
     add_ingress("identity", IDENTITY_HOST, "identity")),
    ("the route", check_route, "identity.chug.gy served by no Ingress",
     lambda v: v.rendered["identity"].remove(v.one("Ingress", "identity", "identity"))),
    ("the route", check_route, "/console served by no Ingress",
     lambda v: v.rendered["identity"].remove(v.one("Ingress", "identity", "identity-console"))),
    ("the route", check_route, "/console given the orchestrator's origin",
     lambda v: console_annotations(v).update({MIDDLEWARES: f"{ORIGIN_REFERENCE},{IDENTITY_REFERENCE}"})),
    ("the route", check_route, "/console not put to the door",
     lambda v: console_annotations(v).pop(MIDDLEWARES)),
    ("the route", check_route, "/console served beside /v1/tenants, through the orchestrator's origin",
     lambda v: identity_ingress(v)["spec"]["rules"][0]["http"]["paths"].append(
         v.one("Ingress", "identity", "identity-console")["spec"]["rules"][0]["http"]["paths"][0])),
    ("the route", check_route, "chug.chug.gy put to the door by identity's Middleware",
     lambda v: v.one("Ingress", "chug", "chug")["metadata"].update(annotations={MIDDLEWARES: IDENTITY_REFERENCE})),
    ("the route", check_route, "an IngressRoute for identity.chug.gy",
     lambda v: v.rendered["identity"].append({"kind": "IngressRoute", "metadata": {"name": "other", "namespace": "identity"}, "spec": {"routes": [{"match": f"Host(`{IDENTITY_HOST}`)"}]}})),
    ("the console's origin", check_origin, "no Middleware",
     lambda v: v.rendered["identity"].remove(v.one(*ORIGIN_MIDDLEWARE))),
    ("the console's origin", check_origin, "any origin",
     lambda v: origin_headers(v).update(accessControlAllowOriginList=["*"])),
    ("the console's origin", check_origin, "a second origin",
     lambda v: origin_headers(v)["accessControlAllowOriginList"].append(OTHER_PRODUCT)),
    ("the console's origin", check_origin, "a pattern beside the origin",
     lambda v: origin_headers(v).update(accessControlAllowOriginListRegex=[r"^https://.*\.chug\.gy$"])),
    ("the console's origin", check_origin, "no credentials",
     lambda v: origin_headers(v).pop("accessControlAllowCredentials")),
    ("the console's origin", check_origin, "DELETE allowed",
     lambda v: origin_headers(v)["accessControlAllowMethods"].append("DELETE")),
    ("the console's origin", check_origin, "GET alone",
     lambda v: origin_headers(v)["accessControlAllowMethods"].remove("POST")),
    ("the console's origin", check_origin, "a second request header",
     lambda v: origin_headers(v)["accessControlAllowHeaders"].append("Authorization")),
    ("the console's origin", check_origin, "no request header",
     lambda v: origin_headers(v).pop("accessControlAllowHeaders")),
    ("the console's origin", check_origin, "no Vary",
     lambda v: origin_headers(v).pop("addVaryHeader")),
    ("the configuration", check_configuration, "a bearer authenticator",
     edit_config(lambda c: c["authenticators"].update(bearer_token={"enabled": True}))),
    ("the configuration", check_configuration, "jwt for the product's audience",
     edit_config(lambda c: c["authenticators"]["jwt"]["config"].update(target_audience=[PRODUCT]))),
    ("the configuration", check_configuration, "jwt with no audience",
     edit_config(lambda c: c["authenticators"]["jwt"]["config"].pop("target_audience"))),
    ("the configuration", check_configuration, "jwt trusting another issuer",
     edit_config(lambda c: c["authenticators"]["jwt"]["config"]["trusted_issuers"].append("https://id.chug.gy"))),
    ("the configuration", check_configuration, "jwt reading the door's own keys",
     edit_config(lambda c: c["authenticators"]["jwt"]["config"].update(jwks_urls=["file:///etc/door-keys/jwks.json"]))),
    ("the configuration", check_configuration, "a hydrator",
     edit_config(lambda c: c["mutators"].update(hydrator={"enabled": True}))),
    ("the configuration", check_configuration, "the session asked by the caller's method",
     edit_config(lambda c: c["authenticators"]["cookie_session"]["config"].pop("force_method"))),
    ("the configuration", check_configuration, "the identity service asked at another host",
     edit_config(lambda c: c["authorizers"]["remote_json"]["config"].update(remote="http://identity.chuggy.svc.cluster.local:8080/check"))),
    ("the configuration", check_configuration, "a sign-in returning to next.chug.gy",
     edit_config(lambda c: c["errors"]["handlers"]["redirect"]["config"].update(to=RETURN_ELSEWHERE))),
    ("the configuration", check_configuration, "Kratos not allowing chug.chug.gy",
     lambda v: set_env(v.one("Deployment", "ory", "kratos"), "SELFSERVICE_ALLOWED_RETURN_URLS", json.dumps(["https://id.chug.gy", IDENTITY_PRODUCT]))),
    ("the configuration", check_configuration, "Kratos not allowing identity.chug.gy",
     lambda v: set_env(v.one("Deployment", "ory", "kratos"), "SELFSERVICE_ALLOWED_RETURN_URLS", json.dumps(["https://id.chug.gy", PRODUCT]))),
    ("the rules", check_rules, "chug-page let through by `allow`",
     edit_rules(lambda r: [x.update(authorizer={"handler": "allow"}) for x in r if x["id"] == "chug-page"])),
    ("the rules", check_rules, "another rule for chug.chug.gy",
     edit_rules(lambda r: r.append({"id": "chug-wide", "match": {"url": f"http<s?>://{HOST}/<.*>", "methods": ["GET"]}}))),
    ("the rules", check_rules, "a rule for another host",
     edit_rules(lambda r: [x["match"].update(url="http<s?>://<.*>/files/<.+>") for x in r if x["id"] == "chug-files"])),
    ("the rules", check_rules, "chug-page by a session alone",
     edit_rules(lambda r: [x.update(authenticators=[{"handler": "cookie_session"}]) for x in r if x["id"] == "chug-page"])),
    ("the rules", check_rules, "chug-tenant by `noop`",
     edit_rules(lambda r: [x["authenticators"].append({"handler": "noop"}) for x in r if x["id"] == "chug-tenant"])),
    ("the rules", check_rules, "chug-sign-in answering POST",
     edit_rules(lambda r: [x["match"]["methods"].append("POST") for x in r if x["id"] == "chug-sign-in"])),
    ("the rules", check_rules, "chug-job-identity answering POST",
     edit_rules(lambda r: [x["match"]["methods"].append("POST") for x in r if x["id"] == "chug-job-identity"])),
    ("the rules", check_rules, "chug-file-upload answering GET",
     edit_rules(lambda r: [x["match"]["methods"].append("GET") for x in r if x["id"] == "chug-file-upload"])),
    ("the rules", check_rules, "chug-files answering POST",
     edit_rules(lambda r: [x["match"]["methods"].append("POST") for x in r if x["id"] == "chug-files"])),
    ("the rules", check_rules, "no chug-page",
     edit_rules(lambda r: r.pop([x["id"] for x in r].index("chug-page")))),
    ("the rules", check_rules, "chug-page signing for next.chug.gy",
     edit_rules(lambda r: [retext("mutators", PRODUCT, OTHER_PRODUCT)(x) for x in r if x["id"] == "chug-page"])),
    ("the rules", check_rules, "chug-tenant asking of next.chug.gy",
     edit_rules(lambda r: [retext("authorizer", PRODUCT, OTHER_PRODUCT)(x) for x in r if x["id"] == "chug-tenant"])),
    ("the rules", check_rules, "chug-tenant sending a browser back to next.chug.gy",
     edit_rules(lambda r: [retext("errors", HOST, OTHER_HOST)(x) for x in r if x["id"] == "chug-tenant"])),
    ("the rules", check_rules, "chug-page sending no browser to sign in",
     edit_rules(lambda r: [x.pop("errors") for x in r if x["id"] == "chug-page"])),
    ("the rules", check_rules, "chug-files on next.chug.gy",
     edit_rules(lambda r: [retext("match", HOST, OTHER_HOST)(x) for x in r if x["id"] == "chug-files"])),
    ("the rules", check_rules, "no identity-machines",
     edit_rules(lambda r: r.pop([x["id"] for x in r].index(IDENTITY_RULE)))),
    ("the rules", check_rules, "identity-machines on any host",
     edit_rules(on_identity(retext("match", IDENTITY_HOST, "<[^/]+>")))),
    ("the rules", check_rules, "identity-machines answering DELETE",
     edit_rules(on_identity(lambda x: x["match"]["methods"].append("DELETE")))),
    ("the rules", check_rules, "identity-machines by a session too",
     edit_rules(on_identity(lambda x: x["authenticators"].append({"handler": "cookie_session"})))),
    ("the rules", check_rules, "identity-machines let through by `allow`",
     edit_rules(on_identity(lambda x: x.update(authorizer={"handler": "allow"})))),
    ("the rules", check_rules, "identity-machines asking of chug.chug.gy",
     edit_rules(on_identity(retext("authorizer", IDENTITY_PRODUCT, PRODUCT)))),
    ("the rules", check_rules, "identity-machines signing for chug.chug.gy too",
     edit_rules(on_identity(retext("mutators", f'"{IDENTITY_PRODUCT}"', f'"{IDENTITY_PRODUCT}","{PRODUCT}"')))),
    ("the rules", check_rules, "identity-machines sending a browser to sign in",
     edit_rules(on_identity(lambda x: x.update(errors=[{"handler": "redirect"}])))),
    ("the rules", check_rules, "no identity-tenants",
     edit_rules(lambda r: r.pop([x["id"] for x in r].index(TENANTS_RULE)))),
    ("the rules", check_rules, "identity-tenants on any host",
     edit_rules(on_tenants(retext("match", IDENTITY_HOST, "<[^/]+>")))),
    ("the rules", check_rules, "identity-tenants matching what is below it",
     edit_rules(on_tenants(retext("match", TENANTS, f"{TENANTS}<.*>")))),
    ("the rules", check_rules, "identity-tenants answering DELETE",
     edit_rules(on_tenants(lambda x: x["match"]["methods"].append("DELETE")))),
    ("the rules", check_rules, "identity-tenants answering GET alone",
     edit_rules(on_tenants(lambda x: x["match"]["methods"].remove("POST")))),
    ("the rules", check_rules, "identity-tenants by Hydra's token alone",
     edit_rules(on_tenants(lambda x: x["authenticators"].pop()))),
    ("the rules", check_rules, "identity-tenants by `noop`",
     edit_rules(on_tenants(lambda x: x["authenticators"].append({"handler": "noop"})))),
    ("the rules", check_rules, "identity-tenants let through by `allow`",
     edit_rules(on_tenants(lambda x: x.update(authorizer={"handler": "allow"})))),
    ("the rules", check_rules, "identity-tenants asking of identity.chug.gy",
     edit_rules(on_tenants(retext("authorizer", PRODUCT, IDENTITY_PRODUCT)))),
    ("the rules", check_rules, "identity-tenants asking of a tenant",
     edit_rules(on_tenants(retext("authorizer", '"tenant":""', '"tenant":"tenant-in"')))),
    ("the rules", check_rules, "identity-tenants signing for chug.chug.gy too",
     edit_rules(on_tenants(retext("mutators", f'"{IDENTITY_PRODUCT}"', f'"{IDENTITY_PRODUCT}","{PRODUCT}"')))),
    ("the rules", check_rules, "identity-tenants sending a browser to sign in",
     edit_rules(on_tenants(lambda x: x.update(errors=[{"handler": "redirect"}])))),
    ("the rules", check_rules, "no identity-tenant-end",
     edit_rules(lambda r: r.pop([x["id"] for x in r].index(END_RULE)))),
    ("the rules", check_rules, "identity-tenant-end on any host",
     edit_rules(on_end(retext("match", IDENTITY_HOST, "<[^/]+>")))),
    ("the rules", check_rules, "identity-tenant-end on chug.chug.gy",
     edit_rules(on_end(retext("match", IDENTITY_HOST, HOST)))),
    ("the rules", check_rules, "identity-tenant-end matching what is below it",
     edit_rules(on_end(retext("match", "/end", "/end<(/.*)?>")))),
    ("the rules", check_rules, "identity-tenant-end matching what is beside it",
     edit_rules(on_end(retext("match", "/end", "/<[a-z]+>")))),
    ("the rules", check_rules, "identity-tenant-end taking what is no slug",
     edit_rules(on_end(retext("match", "<[a-z0-9-]+>", "<[^/]+>")))),
    ("the rules", check_rules, "identity-tenant-end answering GET",
     edit_rules(on_end(lambda x: x["match"]["methods"].append("GET")))),
    ("the rules", check_rules, "identity-tenant-end by Hydra's token alone",
     edit_rules(on_end(lambda x: x["authenticators"].pop()))),
    ("the rules", check_rules, "identity-tenant-end by a session alone",
     edit_rules(on_end(lambda x: x["authenticators"].pop(0)))),
    ("the rules", check_rules, "identity-tenant-end by `noop`",
     edit_rules(on_end(lambda x: x["authenticators"].append({"handler": "noop"})))),
    ("the rules", check_rules, "identity-tenant-end let through by `allow`",
     edit_rules(on_end(lambda x: x.update(authorizer={"handler": "allow"})))),
    ("the rules", check_rules, "identity-tenant-end asking of identity.chug.gy",
     edit_rules(on_end(retext("authorizer", PRODUCT, IDENTITY_PRODUCT)))),
    ("the rules", check_rules, "identity-tenant-end asking of no tenant",
     edit_rules(on_end(retext("authorizer", PATH_TENANT, '"tenant":"",')))),
    ("the rules", check_rules, "identity-tenant-end signing for chug.chug.gy too",
     edit_rules(on_end(retext("mutators", f'"{IDENTITY_PRODUCT}"', f'"{IDENTITY_PRODUCT}","{PRODUCT}"')))),
    ("the rules", check_rules, "identity-tenant-end signing for chug.chug.gy",
     edit_rules(on_end(retext("mutators", IDENTITY_PRODUCT, PRODUCT)))),
    ("the rules", check_rules, "identity-tenant-end sending a browser to sign in",
     edit_rules(on_end(lambda x: x.update(errors=[{"handler": "redirect"}])))),
    *(("the rules", check_rules, f"{rule} {how}", edit_rules(on_rule(rule, change)))
      for rule in (INVITATIONS_RULE, CANCEL_RULE, INVITATION_RULE, ACCEPT_RULE)
      for how, change in (
          ("on any host", retext("match", IDENTITY_HOST, "<[^/]+>")),
          ("on chug.chug.gy", retext("match", IDENTITY_HOST, HOST)),
          ("matching what is below it", lambda x: x["match"].update(url=x["match"]["url"] + "<(/.*)?>")),
          ("answering DELETE", added("match", "methods", "DELETE")),
          ("by `noop`", added("authenticators", None, {"handler": "noop"})),
          ("let through by `allow`", lambda x: x.update(authorizer={"handler": "allow"})),
          ("asking of identity.chug.gy", retext("authorizer", PRODUCT, IDENTITY_PRODUCT)),
          ("signing for chug.chug.gy too", retext("mutators", f'"{IDENTITY_PRODUCT}"', f'"{IDENTITY_PRODUCT}","{PRODUCT}"')),
          ("signing what a client's header says", retext("mutators", '.Header.Get "X-Chuggy-Claims"', '.MatchContext.Header.Get "X-Chuggy-Claims"')),
          ("sending a browser to sign in", lambda x: x.update(errors=[{"handler": "redirect"}])),
      )),
    *(("the rules", check_rules, f"no {rule}", edit_rules(without(rule))) for rule in (INVITATIONS_RULE, CANCEL_RULE, INVITATION_RULE, ACCEPT_RULE)),
    *(("the rules", check_rules, f"{rule} {how}", edit_rules(on_rule(rule, change)))
      for rule in (INVITATIONS_RULE, CANCEL_RULE)
      for how, change in (
          ("by Hydra's token alone", lambda x: x["authenticators"].pop()),
          ("by a session alone", lambda x: x["authenticators"].pop(0)),
          ("asking of no tenant", retext("authorizer", PATH_TENANT, NO_TENANT)),
          ("taking what is no slug", retext("match", SLUG, "<[^/]+>")),
      )),
    *(("the rules", check_rules, f"{rule} {how}", edit_rules(on_rule(rule, change)))
      for rule in (INVITATION_RULE, ACCEPT_RULE)
      for how, change in (
          ("by Hydra's token too", lambda x: x["authenticators"].insert(0, {"handler": "jwt"})),
          ("asking of a tenant", retext("authorizer", NO_TENANT, '"tenant":"tenant-in",')),
          ("signing no addresses", retext("mutators", ADDRESSES, "")),
          ("signing nothing where the session has none", retext("mutators", " | default list", "")),
      )),
    *(("the rules", check_rules, f"{rule} taking what is no UUID", edit_rules(on_rule(rule, retext("match", UUID, "<[^/]+>"))))
      for rule in (CANCEL_RULE, INVITATION_RULE, ACCEPT_RULE)),
    ("the rules", check_rules, "no identity-console", edit_rules(without(CONSOLE_RULE))),
    *(("the rules", check_rules, f"identity-console {how}", edit_rules(on_console(change))) for how, change in (
        ("on any host", retext("match", IDENTITY_HOST, "<[^/]+>")),
        ("on chug.chug.gy", retext("match", IDENTITY_HOST, HOST)),
        ("matching what is beside it", retext("match", BELOW, "<.*>")),
        ("not matching what is below it", retext("match", BELOW, "")),
        ("answering PUT", added("match", "methods", "PUT")),
        ("not answering POST", lambda x: x["match"]["methods"].remove("POST")),
        ("by Hydra's token too", lambda x: x["authenticators"].insert(0, {"handler": "jwt"})),
        ("by `noop`", lambda x: x["authenticators"].append({"handler": "noop"})),
        ("let through by `allow`", lambda x: x.update(authorizer={"handler": "allow"})),
        ("asking of chug.chug.gy", retext("authorizer", IDENTITY_PRODUCT, PRODUCT)),
        ("asking of a tenant", retext("authorizer", NO_TENANT, '"tenant":"tenant-in",')),
        ("signing for chug.chug.gy too", retext("mutators", f'"{IDENTITY_PRODUCT}"', f'"{IDENTITY_PRODUCT}","{PRODUCT}"')),
        ("sending a browser back to chug.chug.gy", lambda x: x["errors"][0]["config"].update(to=f"{SIGN_IN}?return_to={urllib.parse.quote(PRODUCT + '/', safe='')}")),
        ("sending a browser wherever the configuration does", lambda x: x.update(errors=[{"handler": "redirect"}])),
        ("sending what is no browser to sign in", lambda x: x["errors"][0]["config"]["when"][0].pop("request")),
        ("refusing a browser in JSON", lambda x: x.update(errors=IN_JSON)),
    )),
    ("the rules", check_rules, "identity-invitation-cancel answering GET", edit_rules(on_rule(CANCEL_RULE, added("match", "methods", "GET")))),
    ("the rules", check_rules, "identity-invitation answering POST", edit_rules(on_rule(INVITATION_RULE, added("match", "methods", "POST")))),
    ("the rules", check_rules, "identity-invitation-accept answering GET", edit_rules(on_rule(ACCEPT_RULE, added("match", "methods", "GET")))),
    *(("the rules", check_rules, f"{rule} signing the addresses", edit_rules(on_rule(rule, retext("mutators", ANSWERED, ADDRESSES + ANSWERED))))
      for rule in sorted(SIGNED | set(IDENTITY_RULES) - INVITED)),
    ("the key", check_keys, "the template picking `d`",
     lambda v: public_template_text(v).update({PUBLIC_KEY: public_template_text(v)[PUBLIC_KEY].replace('"e")', '"e" "d")')})),
    ("the key", check_keys, "the private set mapped into ory",
     lambda v: edit(v, "ClusterExternalSecret", None, KEYS_SECRET, lambda d: d["spec"]["namespaceSelectors"].append({"matchLabels": {"kubernetes.io/metadata.name": "ory"}}))),
    ("its publication", check_publication, "Hydra no longer broadcasting the access-token set",
     lambda v: set_env(v.one("Deployment", "ory", "hydra"), "WEBFINGER_JWKS_BROADCAST_KEYS", '["hydra.openid.id-token", "chuggy.door"]')),
    ("its publication", check_publication, "the Job asking another admin host",
     lambda v: pod_of(v.one("Job", "ory", JOB))["containers"][0]["command"].__setitem__(4, "http://hydra-public.ory.svc.cluster.local:4444")),
    ("the network", check_network, "identity admitting `chuggy`",
     lambda v: v.of("NetworkPolicy", "identity")[0]["spec"]["ingress"].append({"from": [{"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "chuggy"}}}], "ports": [{"protocol": "TCP", "port": 8080}]})),
    ("the network", check_network, "identity admitting all of `chug`",
     lambda v: v.of("NetworkPolicy", "identity")[0]["spec"]["ingress"][2]["from"][0].pop("podSelector")),
    ("the network", check_network, "identity not admitting Traefik",
     lambda v: v.of("NetworkPolicy", "identity")[0]["spec"]["ingress"].pop(1)),
    ("the network", check_network, "identity admitting all of kube-system",
     lambda v: v.of("NetworkPolicy", "identity")[0]["spec"]["ingress"][1]["from"][0].pop("podSelector")),
    ("the network", check_network, "identity admitting Traefik to every port",
     lambda v: v.of("NetworkPolicy", "identity")[0]["spec"]["ingress"][1].pop("ports")),
    ("the network", check_network, "the door admitting the proxy port",
     lambda v: v.of("NetworkPolicy", NAMESPACE)[0]["spec"]["ingress"][0]["ports"].append({"protocol": "TCP", "port": 4455})),
    ("the network", check_network, "the door let out to 443 anywhere",
     lambda v: v.of("NetworkPolicy", NAMESPACE)[0]["spec"]["egress"].append({"to": [{"ipBlock": {"cidr": "0.0.0.0/0"}}], "ports": [{"protocol": "TCP", "port": 443}]})),
    ("the network", check_network, "the door not let out to Kratos",
     lambda v: v.of("NetworkPolicy", NAMESPACE)[0]["spec"]["egress"].pop(1)),
    ("the network", check_network, "the door not let out to Hydra",
     lambda v: v.of("NetworkPolicy", NAMESPACE)[0]["spec"]["egress"].pop(2)),
]


def run_check(check, render):
    try:
        return check(View(render))
    except Refused as error:
        return [str(error)]


shown = []
for title, check, breakage, change in CHECKS:
    if not any(c is check for _, c, _, _ in shown):
        found = run_check(check, RENDER)
        failures += [f"{title}: {f}" for f in found]
    try:
        copied = broken(RENDER, change)
    except (Refused, AssertionError, KeyError, IndexError) as error:
        failures.append(f"{title}: the broken copy `{breakage}` could not be made: {error}")
        continue
    if not run_check(check, copied):
        failures.append(f"{title}: the broken copy `{breakage}` is not refused")
    shown.append((title, check, breakage, change))

if failures:
    stop("the render does not hold; nothing is run")

VIEW = View(RENDER)
CONFIG, _, RULES_LIST, _ = configuration(VIEW)
TEMPLATE = public_template_text(VIEW)[PUBLIC_KEY]
_, JOB_POD, JOB_CONTAINER = None, pod_of(VIEW.one("Job", "ory", JOB)), pod_of(VIEW.one("Job", "ory", JOB))["containers"][0]
SCRIPT = configmap_file(VIEW, "ory", JOB_POD, JOB_CONTAINER, JOB_CONTAINER["command"][2])

# --- runs ---------------------------------------------------------------------

WORK.mkdir(parents=True, exist_ok=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def b64(data):
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def number(data):
    return int.from_bytes(b64(data), "big")


def verifies(token, key):
    """Whether an RS256 token is signed by the RSA public key `key`."""
    head, body, signature = token.split(".")
    n, e = number(key["n"]), number(key["e"])
    size = (n.bit_length() + 7) // 8
    block = pow(int.from_bytes(b64(signature), "big"), e, n).to_bytes(size, "big")
    digest = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(f"{head}.{body}".encode()).digest()
    return block == b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest


def sign(claims, key):
    """An RS256 token of `claims`, signed by the RSA private key `key`."""
    def encoded(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()
    head = encoded({"alg": "RS256", "typ": "JWT", "kid": key["kid"]})
    body = encoded(claims)
    n, d = number(key["n"]), number(key["d"])
    size = (n.bit_length() + 7) // 8
    digest = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(f"{head}.{body}".encode()).digest()
    block = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    signature = pow(int.from_bytes(block, "big"), d, n).to_bytes(size, "big")
    return f"{head}.{body}." + base64.urlsafe_b64encode(signature).rstrip(b"=").decode()


def public(key):
    return {m: key[m] for m in PUBLIC_MEMBERS if m in key}


def generate():
    result = subprocess.run([OATHKEEPER, "credentials", "generate", "--alg", "RS256"], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)["keys"][0]


def helm(template, private_set):
    chart = WORK / "template-chart"
    (chart / "templates").mkdir(parents=True, exist_ok=True)
    (chart / "Chart.yaml").write_text("apiVersion: v2\nname: door-public-keys\nversion: 0.0.1\n")
    # ESO gives a template the mapped keys as `.`; here they are a dict.
    (chart / "templates" / "out.txt").write_text('{{- with dict "jwks" .Values.jwks -}}' + template + "{{- end -}}")
    (WORK / "private.json").write_text(json.dumps(private_set))
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(WORK)}
    for variable in ("HELM_CACHE_HOME", "HELM_CONFIG_HOME", "HELM_DATA_HOME"):
        env[variable] = str(WORK / variable.lower())
    result = subprocess.run(
        [HELM, "template", "door", str(chart), "--set-file", f"jwks={WORK / 'private.json'}"],
        capture_output=True, text=True, env=env,
    )
    if result.returncode != 0:
        raise Refused(f"helm cannot run the template: {result.stderr.strip()}")
    return json.loads(result.stdout.split("# Source: door-public-keys/templates/out.txt\n", 1)[1])


# The template: a set of two private keys in, their public members out.
FIRST, LAST = generate(), generate()
PRIVATE_SET = {"keys": [FIRST, LAST]}


def check_template(template):
    out = []
    try:
        public = helm(template, PRIVATE_SET)
    except (Refused, ValueError, IndexError) as error:
        return [str(error)], None
    keys = public.get("keys") or []
    if [k.get("kid") for k in keys] != [FIRST["kid"], LAST["kid"]]:
        out.append(f"the template writes the kids {[k.get('kid') for k in keys]}, not the set's")
    for key, private in zip(keys, PRIVATE_SET["keys"]):
        if set(key) != PUBLIC_MEMBERS or any(key[m] != private[m] for m in PUBLIC_MEMBERS):
            out.append(f"the template writes {sorted(key)} of {key.get('kid')}, not its public members alone")
    return out, public


found, PUBLIC_SET = check_template(TEMPLATE)
failures += [f"the template, run: {f}" for f in found]
if not check_template(TEMPLATE.replace('"e")', '"e" "d")'))[0]:
    failures.append("the template, run: the broken copy picking `d` is not refused")

# --- the publication, against a stand-in Hydra ---------------------------------


class Hydra(BaseHTTPRequestHandler):
    """Hydra's admin and public ports at one address: `mode` is what it
    does wrong, if anything."""

    mode = "honest"
    held = None
    puts = []
    own = {"kty": "RSA", "kid": "hydra-own", "use": "sig", "alg": "RS256", "n": "AQAB", "e": "AQAB"}

    def log_message(self, *args):
        pass

    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_PUT(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        Hydra.puts.append((self.path, body))
        if self.path != f"/admin/keys/{HYDRA_SET}":
            return self.reply(404, {})
        Hydra.held = body["keys"]
        self.reply(200, body)

    def do_GET(self):
        held = list(Hydra.held or [])
        if self.path == f"/admin/keys/{HYDRA_SET}":
            return self.reply(200, {"keys": held + ([Hydra.own] if Hydra.mode == "keeps-its-own" else [])})
        if self.path == "/.well-known/jwks.json":
            published = [Hydra.own] + (held if Hydra.mode != "unpublished" else [])
            if Hydra.mode == "leaks":
                published = [dict(k, d="AQAB") for k in published]
            return self.reply(200, {"keys": published})
        self.reply(404, {})


hydra_port = free_port()
hydra_server = ThreadingHTTPServer(("127.0.0.1", hydra_port), Hydra)
threading.Thread(target=hydra_server.serve_forever, daemon=True).start()
(WORK / "publish-keys.py").write_text(SCRIPT)


def publish(public_set, mode):
    Hydra.mode, Hydra.held, Hydra.puts = mode, None, []
    (WORK / "public.json").write_text(json.dumps(public_set))
    url = f"http://127.0.0.1:{hydra_port}"
    result = subprocess.run(
        [sys.executable, "-I", str(WORK / "publish-keys.py"), str(WORK / "public.json"), url, url],
        capture_output=True, text=True,
    )
    return result.returncode, list(Hydra.puts)


if PUBLIC_SET:
    status, puts = publish(PUBLIC_SET, "honest")
    if status != 0 or puts != [(f"/admin/keys/{HYDRA_SET}", PUBLIC_SET)]:
        failures.append(f"the Job's script exits {status} having PUT {puts}, not 0 having PUT the template's set")
    for mode in ("keeps-its-own", "unpublished", "leaks"):
        status, _ = publish(PUBLIC_SET, mode)
        if status != 1:
            failures.append(f"the Job's script exits {status} against a Hydra that {mode}, not 1")
    status, puts = publish(PRIVATE_SET, "honest")
    if status != 2 or puts:
        failures.append(f"the Job's script exits {status} on a private set having PUT {len(puts)}, not 2 having PUT nothing")
hydra_server.shutdown()

# --- the rules, in Oathkeeper ---------------------------------------------------

PERSON = "person-0000"
ALLOWED_TENANT, REFUSED_TENANT = "tenant-in", "tenant-out"
SESSION = f"{SESSION_COOKIE}=alive"


def address(value, verified):
    """One of an identity's `verifiable_addresses`, as Kratos v26.2.0 answers it."""
    at = {"verified_at": "2026-01-02T03:04:05.678901Z"} if verified else {}
    return {
        "id": "5f0c1b7e-8a52-4a0e-9d0b-3c1d2e4f5a6b", "value": value, "verified": verified, "via": "email",
        "status": "completed" if verified else "sent", **at, "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-02T03:04:05Z",
    }


PROVEN = address("invited@example.com", True)
# Every live session, by its cookie's value, and the list its identity has;
# "missing" has none.
SESSIONS = {
    "alive": [PROVEN],
    "unverified": [address("invited@example.com", False)],
    "both": [address("other@example.com", False), PROVEN],
    "empty": [],
    "null": None,
    "missing": ...,
    "quoted": [address('"}],"tenant":"forged","x":[{"{{ .Subject }}\\<&é\n@example.com', True)],
}
# What a client sends in the hope of an address it has not proven, by headers
# and in Hydra's token.
FORGED_ADDRESSES = [address("forged@example.com", True)]
FORGED = {
    "X-Chuggy-Claims": json.dumps({"tenant": "forged", "verifiable_addresses": FORGED_ADDRESSES}),
    **{h: json.dumps(FORGED_ADDRESSES) for h in ("verifiable_addresses", "Verifiable-Addresses", "X-Verifiable-Addresses")},
}
FORGED_CLAIMS = {"verifiable_addresses": FORGED_ADDRESSES, "identity": {"verifiable_addresses": FORGED_ADDRESSES}}
# The claims of the door's tokens at identity.chug.gy, `verifiable_addresses` aside.
CLAIMED = {"aud", "exp", "iat", "iss", "jti", "nbf", "sub", "tenant"}
KRATOS_URL = dig(CONFIG, "authenticators", "cookie_session", "config", "check_session_url")
HYDRA_KEYS_URL = dig(CONFIG, "authenticators", "jwt", "config", "jwks_urls")[0]
# Hydra's access-token key, and one it does not publish. Hydra publishes the
# door's keys beside its own, so the door's token verifies by Hydra's set.
HYDRA_KEY, STRANGER_KEY = generate(), generate()
IDENTITY_URL = dig(CONFIG, "authorizers", "remote_json", "config", "remote")


class StandIns(BaseHTTPRequestHandler):
    """Kratos and the identity service, at the addresses the configuration
    names, reached as a proxy: every call is recorded."""

    calls = []

    def log_message(self, *args):
        pass

    def answer(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        call = {"method": self.command, "url": self.path, "cookie": self.headers.get("Cookie"), "body": body}
        StandIns.calls.append(call)
        if self.path == HYDRA_KEYS_URL and self.command == "GET":
            published = [public(HYDRA_KEY)] + [public(k) for k in PRIVATE_SET["keys"]]
            return self.reply(200, {"keys": published})
        if self.path.split("?")[0] == KRATOS_URL:
            for cookie in re.split(r";\s*", self.headers.get("Cookie") or ""):
                key, _, value = cookie.partition("=")
                if key == SESSION_COOKIE and value in SESSIONS:
                    held = {} if SESSIONS[value] is ... else {"verifiable_addresses": SESSIONS[value]}
                    return self.reply(200, {"id": "session", "active": True, "identity": {"id": PERSON, **held}})
            return self.reply(401, {"error": {"code": 401}})
        if self.path == IDENTITY_URL and self.command == "POST":
            asked = json.loads(body)
            call["asked"] = asked
            # The service's own rule of origins: a cookie's request that is
            # not a safe method comes from the product's own.
            safe = not asked.get("cookie") or asked.get("method") in ("GET", "HEAD", "OPTIONS")
            if asked.get("tenant") in ("", ALLOWED_TENANT) and (safe or asked.get("origin") == asked.get("product")):
                claims = {"sub": asked.get("person"), "tenant": asked.get("tenant")}
                return self.reply(200, {}, {"X-Chuggy-Claims": json.dumps(claims)})
            return self.reply(403, {})
        self.reply(502, {})

    def reply(self, status, body, headers=None):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = answer


stand_in_port = free_port()
stand_in_server = ThreadingHTTPServer(("127.0.0.1", stand_in_port), StandIns)
threading.Thread(target=stand_in_server.serve_forever, daemon=True).start()


class Door:
    """Oathkeeper run on the configuration and rules given, the key file and
    rules file at paths here, and its two ports free ones."""

    def __init__(self, config, rules, label):
        config = copy.deepcopy(config)
        directory = WORK / label
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "rules.json").write_text(json.dumps(rules))
        (directory / "jwks.json").write_text(json.dumps(PRIVATE_SET))
        config["access_rules"]["repositories"] = [f"file://{directory / 'rules.json'}"]
        config["mutators"]["id_token"]["config"]["jwks_url"] = f"file://{directory / 'jwks.json'}"
        self.api = free_port()
        config["serve"] = {"api": {"port": self.api, "host": "127.0.0.1"}, "proxy": {"port": free_port(), "host": "127.0.0.1"}}
        (directory / "config.yaml").write_text(yaml.safe_dump(config))
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(directory), "HTTP_PROXY": f"http://127.0.0.1:{stand_in_port}"}
        self.log = open(directory / "oathkeeper.log", "w")
        self.process = subprocess.Popen(
            [OATHKEEPER, "serve", "--config", str(directory / "config.yaml"), "--sqa-opt-out"],
            stdout=self.log, stderr=subprocess.STDOUT, env=env,
        )
        for _ in range(300):
            try:
                if self.decide("GET", "/health/ready", raw=True)[0] == 200:
                    return
            except OSError:
                pass
            if self.process.poll() is not None:
                break
            time.sleep(0.1)
        self.close()
        raise Refused(f"Oathkeeper did not start on the configuration ({label}): {(directory / 'oathkeeper.log').read_text()[-2000:]}")

    def decide(self, method, path, host=HOST, proto="http", headers=None, raw=False):
        connection = http.client.HTTPConnection("127.0.0.1", self.api, timeout=10)
        sent = {} if raw else {
            "X-Forwarded-Method": method, "X-Forwarded-Proto": proto, "X-Forwarded-Host": host, "X-Forwarded-Uri": path,
        }
        sent.update(headers or {})
        connection.request("GET", path if raw else "/decisions", headers=sent)
        response = connection.getresponse()
        response.read()
        connection.close()
        return response.status, {k.lower(): v for k, v in response.getheaders()}

    def close(self):
        self.process.terminate()
        self.process.wait(timeout=10)
        self.log.close()


def calls_during(action):
    StandIns.calls.clear()
    result = action()
    return result, list(StandIns.calls)


def claims_of(headers):
    token = (headers.get("authorization") or "").removeprefix("Bearer ")
    if token.count(".") != 2:
        return None, None, None
    head, body, _ = token.split(".")
    return token, json.loads(b64(head)), json.loads(b64(body))


def access_token(key=None, **changes):
    """Hydra's access token for the chug CLI, as Hydra's JWT strategy makes
    one, with `changes` over its claims."""
    now = int(time.time())
    claims = {
        "iss": ISSUER, "sub": PERSON, "aud": [DOOR_AUDIENCE], "client_id": "chug", "exp": now + 900, "iat": now, "nbf": now,
        "jti": "access", "scp": ["openid", "offline_access"], "ext": {},
    }
    claims.update(changes)
    return sign({k: v for k, v in claims.items() if v is not None}, key or HYDRA_KEY)


def asked_identity(calls):
    return [c.get("asked") for c in calls if c["url"] == IDENTITY_URL]


def check_door(config, rules, label):
    """The orchestrator's rules, run."""
    out = []
    try:
        running = Door(config, rules, label)
    except Refused as error:
        return [str(error)]
    decide = running.decide
    try:
        cookie = {"Cookie": f"{SESSION}; other=1", "Origin": PRODUCT}

        # A tenant's URL, allowed: Kratos by GET with the session alone, the
        # identity service with all it decides by, and a token it can verify.
        for proto in ("http", "https"):
            (status, headers), calls = calls_during(lambda: decide("GET", f"/v1/tenants/{ALLOWED_TENANT}/runs?x=1", proto=proto, headers=cookie))
            kratos = [c for c in calls if c["url"].split("?")[0] == KRATOS_URL]
            expected = {"person": PERSON, "tenant": ALLOWED_TENANT, "product": PRODUCT, "method": "GET", "origin": PRODUCT, "cookie": True}
            if status != 200 or [(c["method"], SESSION in re.split(r";\s*", c["cookie"] or "")) for c in kratos] != [("GET", True)] or asked_identity(calls) != [expected]:
                out.append(f"a tenant's URL by {proto} is {status} having asked {calls}, not 200 having asked Kratos and then the identity service {expected}")
            token, head, claims = claims_of(headers)
            published = {k["kid"]: k for k in (PUBLIC_SET or {}).get("keys") or []}
            if not token or head.get("alg") != "RS256" or head.get("kid") != LAST["kid"] or not verifies(token, published.get(head.get("kid"), LAST)):
                out.append(f"the door's token is {head}, not RS256 by the set's last key, {LAST['kid']}, as published")
            elif head.get("kid") not in published:
                out.append(f"the door signs with {head.get('kid')}, which the published set does not carry")
            elif (claims.get("iss"), claims.get("aud"), claims.get("sub"), claims.get("tenant"), claims.get("exp", 0) - claims.get("iat", 0)) != (
                ISSUER, [PRODUCT], PERSON, ALLOWED_TENANT, 300,
            ) or "verifiable_addresses" in claims:
                out.append(f"the door's token claims {claims}, not {ISSUER}'s for {PRODUCT}, {PERSON} in {ALLOWED_TENANT}, for five minutes")

        # A page, not a tenant's: the identity service asked all the same.
        (status, headers), calls = calls_during(lambda: decide("GET", "/runs/new", headers=cookie))
        if status != 200 or [(a.get("tenant"), a.get("person")) for a in asked_identity(calls)] != [("", PERSON)] or not claims_of(headers)[0]:
            out.append(f"a page is {status} having asked the identity service {asked_identity(calls)}, not 200 having asked it of no tenant")

        # Refused by the identity service: 403. Its method, as the caller's.
        (status, _), calls = calls_during(lambda: decide("GET", f"/v1/tenants/{REFUSED_TENANT}", headers=cookie))
        if status != 403 or [a.get("tenant") for a in asked_identity(calls)] != [REFUSED_TENANT]:
            out.append(f"a tenant the identity service refuses is {status}, having asked it {asked_identity(calls)}")
        (status, _), calls = calls_during(lambda: decide("DELETE", f"/v1/tenants/{ALLOWED_TENANT}/x", headers=cookie))
        if status != 200 or [c["method"] for c in calls if c["url"].split("?")[0] == KRATOS_URL] != ["GET"] or [a.get("method") for a in asked_identity(calls)] != ["DELETE"]:
            out.append(f"a DELETE is {status} having asked {calls}, not Kratos by GET and the identity service of a DELETE")
        (status, _), calls = calls_during(lambda: decide("POST", "/", headers={"Cookie": SESSION, "Origin": "https://elsewhere.example"}))
        if status != 403 or [a.get("origin") for a in asked_identity(calls)] != ["https://elsewhere.example"]:
            out.append(f"another site's POST is {status}, having asked {asked_identity(calls)}")

        # A client's own claims are not the token's.
        forged = dict(cookie, **{"X-Chuggy-Claims": json.dumps({"tenant": REFUSED_TENANT, "sub": "someone"})})
        (status, headers), _ = calls_during(lambda: decide("GET", f"/v1/tenants/{ALLOWED_TENANT}", headers=forged))
        claims = claims_of(headers)[2] or {}
        if status != 200 or (claims.get("tenant"), claims.get("sub")) != (ALLOWED_TENANT, PERSON):
            out.append(f"a forged X-Chuggy-Claims makes the token {claims}")

        # Without a session: a browser to sign in, anything else 401, a
        # bearer token too; and a dead session 401.
        (status, headers), calls = calls_during(lambda: decide("GET", f"/v1/tenants/{ALLOWED_TENANT}", headers={"Accept": "text/html"}))
        to = f"{SIGN_IN}?return_to={urllib.parse.quote(PRODUCT + '/', safe='')}"
        if status != 302 or headers.get("location") != to or asked_identity(calls):
            out.append(f"a browser without a session is {status} to {headers.get('location')}, not sent to {to}")
        for extra in ({}, {"Authorization": "Bearer a-token"}, {"Cookie": f"{SESSION_COOKIE}=dead"}):
            (status, _), calls = calls_during(lambda: decide("GET", "/", headers=extra))
            if status != 401 or asked_identity(calls):
                out.append(f"a request carrying {extra or 'nothing'} is {status}, not 401 without asking the identity service")

        # Hydra's access token for the door, without a cookie: the person is
        # its subject, asked of the identity service as a session's is, and
        # the door's own token is what the product is given.
        bearer = {"Authorization": f"Bearer {access_token()}"}
        door_token = None
        for path, tenant in ((f"/v1/tenants/{ALLOWED_TENANT}/runs", ALLOWED_TENANT), ("/runs/new", "")):
            (status, headers), calls = calls_during(lambda: decide("POST", path, headers=bearer))
            expected = {"person": PERSON, "tenant": tenant, "product": PRODUCT, "method": "POST", "origin": "", "cookie": False}
            token, head, claims = claims_of(headers)
            if status != 200 or asked_identity(calls) != [expected] or [c for c in calls if c["url"].split("?")[0] == KRATOS_URL]:
                out.append(f"Hydra's access token at {path} is {status} having asked {calls}, not 200 having asked the identity service {expected} alone")
            elif not token or (head.get("kid"), claims.get("iss"), claims.get("aud"), claims.get("sub")) != (LAST["kid"], ISSUER, [PRODUCT], PERSON):
                out.append(f"Hydra's access token at {path} becomes {head} {claims}, not the door's token for {PRODUCT} of {PERSON}")
            else:
                door_token = token
        (status, _), calls = calls_during(lambda: decide("GET", f"/v1/tenants/{REFUSED_TENANT}", headers=bearer))
        if status != 403 or [a.get("person") for a in asked_identity(calls)] != [PERSON]:
            out.append(f"Hydra's access token at a tenant the identity service refuses is {status}, having asked it {asked_identity(calls)}")

        # Any other token is 401, asking no one.
        refused = {
            "an ID token": access_token(aud=["chug"], scp=None, at_hash="x"),
            "an expired token": access_token(exp=int(time.time()) - 600, iat=int(time.time()) - 1500, nbf=int(time.time()) - 1500),
            "another client's": access_token(aud=["https://app.chug.gy/api"], client_id="chuggy-ui"),
            "another issuer's": access_token(iss="https://id.chug.gy"),
            "another key's": access_token(STRANGER_KEY),
            "the door's own, sent back": door_token,
            "one of no audience": access_token(aud=None),
        }
        for what, token in refused.items():
            if token is None:
                continue
            for path in (f"/v1/tenants/{ALLOWED_TENANT}", "/"):
                (status, _), calls = calls_during(lambda: decide("GET", path, headers={"Authorization": f"Bearer {token}"}))
                asked = [c for c in calls if c["url"] != HYDRA_KEYS_URL]
                if status != 401 or asked:
                    out.append(f"{what} at {path} is {status} having asked {asked}, not 401 asking no one but Hydra for its keys")

        # Every URL at the host, without a session, by every method: what
        # is not open asks for a session, and an open one is let through by
        # its methods alone, asking no one.
        documents = [f"/job-identity/{t}/{d}" for t in ("chuggy", "a.b_c~d-1", "x" * 64) for d in (".well-known/openid-configuration", "jwks")]
        exact = ["/v1/tenants/x/sign-in", "/client/chug.mjs", "/client/chug.mjs.sha256", "/client/install.sh", *documents]

        def opened(method, path):
            if re.fullmatch(r"/files/[^/]+", path) and method == "PUT":
                return True
            if method not in ("GET", "HEAD"):
                return False
            return path.startswith("/files/") or path in exact

        def nobodys(method, path):
            return path.startswith("/files/") or path in exact

        paths = [
            "/", "/index.html", "/v1/tenants/x", "/v1/tenants/x/y", "/v1/other", "/x/files/y", "/files", "/files/app.js", "/files/a/b.css",
            "/v1/tenants/x/sign-in", "/v1/tenants/x/sign-in/invitations", "/v1/tenants/x/sign-inx", "/v1/sign-in",
            "/client/chug.mjs", "/client/chug.mjs.sha256", "/client/install.sh", "/client/other", "/client/chug.mjsx",
            *documents, "/job-identity", "/job-identity/chuggy", "/job-identity/jwks", "/job-identity/chuggy/jwksx", "/job-identity/chuggy/jwks/x",
            "/job-identity/chuggy/.well-known", "/job-identity/chuggy/xwell-known/openid-configuration", "/job-identity/chuggy/x/jwks",
            "/job-identity/.x/jwks", f"/job-identity/{'x' * 65}/jwks", "/job-identity/a%2Fb/jwks", "/x/job-identity/chuggy/jwks",
        ]
        for path in paths:
            for method in METHODS + ["OPTIONS"]:
                (status, headers), calls = calls_during(lambda: decide(method, path))
                is_open = opened(method, path)
                wanted = 200 if is_open else 404 if method not in METHODS or nobodys(method, path) else 401
                if status != wanted or (is_open and (calls or "authorization" in headers)):
                    out.append(f"{method} {path} without a session is {status} having asked {calls}, not {wanted}")
        (status, _), calls = calls_during(lambda: decide("GET", f"/files/../v1/tenants/{REFUSED_TENANT}/x", headers=cookie))
        if status != 403:
            out.append(f"a path climbing out of /files/ is {status}, not asked of the identity service and refused")

        # Every other host is no rule's.
        for other in ("app.chug.gy", OTHER_HOST, f"{HOST}.example.com", f"x{HOST}", "chug.gy"):
            for path in ("/", "/files/app.js", f"/v1/tenants/{ALLOWED_TENANT}"):
                (status, _), calls = calls_during(lambda: decide("GET", path, host=other, headers=cookie))
                if status != 404 or calls:
                    out.append(f"{other}{path} is {status} having asked {calls}, not 404")
    finally:
        running.close()
    return out


MACHINES = f"/v1/tenants/{ALLOWED_TENANT}/machines"
END, REFUSED_END = (f"/v1/tenants/{t}/end" for t in (ALLOWED_TENANT, REFUSED_TENANT))
ID = "0b9e7c52-3f1d-4a68-9c0e-5d2f7a81b364"
INVITATIONS, REFUSED_INVITATIONS = (f"/v1/tenants/{t}/invitations" for t in (ALLOWED_TENANT, REFUSED_TENANT))
CANCEL, REFUSED_CANCEL = (f"{of}/{ID}/cancel" for of in (INVITATIONS, REFUSED_INVITATIONS))
INVITATION = f"/v1/invitations/{ID}"
ACCEPT = f"{INVITATION}/accept"
# /console with a letter of its own encoded: no rule's, and Traefik decodes it
# before the door.
CONSOLE_ENCODED = "/c%6Fnsole"
# What no rule at identity.chug.gy matches, by GET with a token it would take.
UNMATCHED = [
    "/", "/check", "/healthz", "/readyz", "/v1/tenants/x", "/v1/tenantsx", "/v1/tenants;x", "/v1/tenants/x/people", "/v1/tenants/x/machinesx",
    "/v1/tenants/machines", "/v1/tenants/x/y/machines", "/x/v1/tenants/x/machines", "/v1/tenants/x/sign-in", "/files/app.js",
    # Doubled slashes and dot segments that come to another path.
    "//check", "//healthz", "/v1/tenants//machines", "/v1/tenants/x/machines/../people", "/v1/tenants/x/machines/..", "/v1/tenants/x/machines/../../../../check",
    # Encoded: the slashes, the dots, and a letter of the path's own.
    "/v1/tenants/x%2Fmachines", "/v1/tenants%2Fx/machines", "/v1/tenants/x/machines%2F1", "/v1/tenants/x/machines/%2F", "/v1/tenants/a%2Fb/machines",
    "/v1/tenants/x/machines/%2e%2e/people", "/v1/tenants/x/machines/%2E%2E/%2E%2E/%2E%2E/%2E%2E/check", "/v1/tenants/%2e%2e/%2e%2e/check",
    "/v1/tenants%2F", "/v1%2Ftenants", "/v1/%74enants", "/v1/tenants/%2e", "/v1/tenants/x/%2e%2e", "/v1/tenants%3Fx", "/v1/tenants%0a",
    "/v1/tenants/x/machine%73", "/v1/tenants/%2e/machines", "/v1/tenants/x/machines/..%2f..%2fpeople", "/v1/tenants/x/machines/a%5Cb", "/%63heck",
    # Below, beside and about a tenant's end.
    f"{END}/now", f"{END}ed", f"{END};x", f"{END}/../people", f"/x{END}", "/v1/tenants/end", "/v1/tenants//end", "/v1/tenants/x/y/end", "/v1/tenants/X/end",
    f"{END}%2F", f"{END}%2Fnow", f"/v1/tenants/{ALLOWED_TENANT}%2Fend", f"/v1/tenants/{ALLOWED_TENANT}/%65nd", "/v1/tenants/a%2Fb/end", "/v1/tenants/%2e/end",
    # And its invitations, and an invitation.
    f"{INVITATIONS}x", f"{INVITATIONS};x", f"{INVITATIONS}/{ID}", f"{INVITATIONS}/{ID}/accept", f"{INVITATIONS}/x/cancel", f"{INVITATIONS}/cancel",
    f"{CANCEL}/now", f"{CANCEL}led", f"{INVITATIONS}/{ID.upper()}/cancel", f"{INVITATIONS}/{ID}0/cancel", "/v1/tenants/X/invitations", "/v1/tenants//invitations",
    "/v1/tenants/x/y/invitations", "/v1/tenants/a%2Fb/invitations", f"{INVITATIONS}%2F", f"{INVITATIONS}%2F{ID}/cancel", f"{INVITATIONS}/{ID}%2Fcancel",
    "/v1/invitations", "/v1/invitations/", "/v1/invitationsx", f"/v1/invitationsx/{ID}", "/v1/invitations/x", "/v1/invitations/x/accept", f"/v1/invitations//accept",
    f"{INVITATION}0", f"/v1/invitations/{ID.upper()}", f"/v1/invitations/{ID.replace('-', '')}", f"{INVITATION}/cancel", f"{INVITATION};x", f"{ACCEPT}/now", f"{ACCEPT}ed",
    # Beside and about the console.
    "/consolex", "/console;x", "/Console", "/x/console", "/console/../check", "/console/x/../../check", "/console/%2e%2e/check", "/console/..%2fcheck",
    "/console%2Fx", "/console%2F", "/console/x%2Fy", "/console/%0a", CONSOLE_ENCODED, "/v1/console",
    f"{ACCEPT}/../decline", f"/x{INVITATION}", f"/v1/invitations%2F{ID}", f"{INVITATION}%2Faccept", f"{INVITATION}%0a", f"{INVITATION}%2F", f"/v1/invitations/{ID}%20",
]
# Those that come to a tenant's machines are that path once resolved.
RESOLVED = [f"/{MACHINES}", f"/v1//tenants/{ALLOWED_TENANT}//machines", f"/v1/tenants/x/../{ALLOWED_TENANT}/machines", f"/v1/tenants/{ALLOWED_TENANT}/people/../machines"]

# Those that come to /v1/tenants are that path once resolved, as is one with a
# slash at its end; a query string is no part of what is matched, asked or signed.
TENANTS_RESOLVED = [
    TENANTS, f"{TENANTS}/", f"{TENANTS}//", f"/{TENANTS}", "/v1//tenants", "/v1/./tenants", f"{TENANTS}/.", f"{TENANTS}/x/..", f"/x/..{TENANTS}",
    f"{TENANTS}?person=someone", f"{TENANTS}?person=someone&tenant={REFUSED_TENANT}",
]
# And those that come to a tenant's end.
END_RESOLVED = [
    END, f"{END}/", f"/{END}", f"/v1//tenants/{ALLOWED_TENANT}//end", f"/v1/tenants/x/../{ALLOWED_TENANT}/end", f"{END}/now/..",
    f"{END}?person=someone&tenant={REFUSED_TENANT}",
]


def spelt(path):
    """Spellings that come to `path` once resolved."""
    return [path, f"{path}/", f"/{path}", path.replace("/", "//"), f"/x/..{path}", f"{path}/now/..", f"{path}?person=someone&tenant={REFUSED_TENANT}"]


# All a session is let through to: by each method, each path and the spellings
# that come to it.
BY_SESSION = {
    "GET": {TENANTS: TENANTS_RESOLVED, INVITATIONS: spelt(INVITATIONS), INVITATION: spelt(INVITATION)},
    "POST": {TENANTS: TENANTS_RESOLVED, END: END_RESOLVED, INVITATIONS: spelt(INVITATIONS), CANCEL: spelt(CANCEL), ACCEPT: spelt(ACCEPT)},
}
# Those of them that take Hydra's token too, and those that do not.
OWNERS = [("GET", INVITATIONS), ("POST", INVITATIONS), ("POST", CANCEL)]
INVITEDS = [("GET", INVITATION), ("POST", ACCEPT)]

# What the console's rule takes: /console, what is below it, and the spellings
# that come to it.
CONSOLE_PATHS = [*spelt(CONSOLE), f"{CONSOLE}/app.js", f"{CONSOLE}/tenants/{ID}/end", f"/v1/..{CONSOLE}/people"]


def check_console(decide, bearer):
    """/console's rule, run."""
    out = []
    own = {"Cookie": f"{SESSION}; other=1", "Origin": IDENTITY_PRODUCT}
    beside_token = dict(own, **bearer)
    for method, path, sent in [(m, p, s) for m in ("GET", "HEAD", "POST") for p in CONSOLE_PATHS for s in (own, beside_token)] + [
        ("GET", p, {"Cookie": SESSION}) for p in CONSOLE_PATHS
    ]:
        for proto in ("http", "https"):
            (status, headers), calls = decide(method, path, dict(sent, **FORGED), proto=proto)
            expected = {"person": PERSON, "tenant": "", "product": IDENTITY_PRODUCT, "method": method, "origin": sent.get("Origin", ""), "cookie": True}
            token, _, claims = claims_of(headers)
            if status != 200 or asked_identity(calls) != [expected]:
                out.append(f"{method} {path} with a session is {status} having asked {calls}, not 200 having asked the identity service {expected}")
            elif not token or (claims.get("aud"), claims.get("sub"), claims.get("tenant")) != ([IDENTITY_PRODUCT], PERSON, "") or set(claims) != CLAIMED or not verifies(token, LAST):
                out.append(f"{method} {path} with a session becomes {claims}, not the door's token for {IDENTITY_PRODUCT} alone, of {PERSON} in no tenant")
    for origin in CONSOLE_OTHER_ORIGINS:
        (status, headers), _ = decide("POST", CONSOLE, dict({} if origin is None else {"Origin": origin}, Cookie=SESSION, Accept="text/html"))
        if status != 403 or "location" in headers or not headers.get("content-type", "").startswith("application/json"):
            out.append(f"POST {CONSOLE} with a session from the origin {origin} is {status} {headers}, not 403 in JSON")
    for what, sent in (("nothing", {}), ("Hydra's token", bearer), ("a session that has ended", {"Cookie": f"{SESSION_COOKIE}=dead"})):
        for method, path in [(m, p) for m in ("GET", "HEAD", "POST") for p in (CONSOLE, f"{CONSOLE}/tenants")]:
            for accept, wanted in (("text/html", 302), ("application/json", 401), (None, 401)):
                (status, headers), calls = decide(method, path, dict(sent, **({"Accept": accept} if accept else {})))
                answered = headers.get("location") == CONSOLE_SIGN_IN if wanted == 302 else (
                    "location" not in headers and headers.get("content-type", "").startswith("application/json"))
                if status != wanted or not answered or asked_identity(calls) or "authorization" in headers:
                    out.append(f"{method} {path} carrying {what}, accepting {accept}, is {status} {headers}, not {wanted}, to {CONSOLE_SIGN_IN} or in JSON, not asking the identity service")
    return out


def check_identity(config, rules, label):
    """identity.chug.gy's rules, run."""
    out = []
    try:
        running = Door(config, rules, label)
    except Refused as error:
        return [str(error)]

    def decide(method, path, headers=None, host=IDENTITY_HOST, proto="https"):
        return calls_during(lambda: running.decide(method, path, host=host, proto=proto, headers=headers))

    try:
        bearer = {"Authorization": f"Bearer {access_token(**FORGED_CLAIMS)}"}
        door_token = None

        # Let through: the identity service asked of the path's tenant, and
        # the door's token for this product alone.
        for method, path in (
            ("GET", MACHINES), ("POST", MACHINES), ("GET", f"{MACHINES}?x=1"), ("GET", f"{MACHINES}/a-1"), ("POST", f"{MACHINES}/a-1/keys"), ("POST", f"{MACHINES}/a-1/end"),
            *(("GET", p) for p in RESOLVED),
        ):
            for proto in ("http", "https"):
                (status, headers), calls = decide(method, path, bearer, proto=proto)
                expected = {"person": PERSON, "tenant": ALLOWED_TENANT, "product": IDENTITY_PRODUCT, "method": method, "origin": "", "cookie": False}
                token, head, claims = claims_of(headers)
                if status != 200 or asked_identity(calls) != [expected] or [c for c in calls if c["url"].split("?")[0] == KRATOS_URL]:
                    out.append(f"{method} {path} with Hydra's token is {status} having asked {calls}, not 200 having asked the identity service {expected} alone")
                elif not token or (head.get("alg"), head.get("kid"), claims.get("iss"), claims.get("aud"), claims.get("sub"), claims.get("tenant")) != (
                    "RS256", LAST["kid"], ISSUER, [IDENTITY_PRODUCT], PERSON, ALLOWED_TENANT,
                ) or not verifies(token, LAST):
                    out.append(f"{method} {path} with Hydra's token becomes {head} {claims}, not the door's token for {IDENTITY_PRODUCT} alone, of {PERSON}")
                else:
                    door_token = token

        # A person's own tenants, and a new one: by Hydra's token or by a
        # session, from the console's page too, asked of no tenant and signed
        # so; a tenant's end and its invitations, by either, asked of the
        # path's tenant and signed so; and an invitation, by a session alone,
        # asked of no tenant, signed with the addresses Kratos holds of it, and
        # no other. A POST with a session is the console's alone.
        console = {"Cookie": f"{SESSION}; other=1", "Origin": PRODUCT}
        by_token, by_console = ("Hydra's token", bearer, False), ("a session from the console", console, True)
        beside_token = ("the console's session beside Hydra's token", dict(console, **bearer), True)
        holding = [
            (f"a session whose addresses are {which}", {"Cookie": f"{SESSION_COOKIE}={which}", "Origin": PRODUCT}, True) for which in SESSIONS
        ]
        for method, (what, sent, asks_kratos), paths, tenant in (
            *((m, by_token, TENANTS_RESOLVED, "") for m in ("GET", "POST")),
            ("GET", ("a session", {"Cookie": SESSION}, True), TENANTS_RESOLVED, ""),
            *((m, by_console, TENANTS_RESOLVED, "") for m in ("GET", "POST")),
            *(("POST", by, END_RESOLVED, ALLOWED_TENANT) for by in (by_token, by_console)),
            *((m, by, BY_SESSION[m][p], ALLOWED_TENANT) for m, p in OWNERS for by in (by_token, by_console)),
            *((m, by_console, BY_SESSION[m][p], "") for m, p in INVITEDS),
            *((m, by, [p], "") for m, p in INVITEDS for by in (beside_token, *holding)),
        ):
            for path in paths:
                for proto in ("http", "https"):
                    (status, headers), calls = decide(method, path, dict(sent, **FORGED), proto=proto)
                    expected = {"person": PERSON, "tenant": tenant, "product": PRODUCT, "method": method, "origin": sent.get("Origin", ""), "cookie": asks_kratos}
                    kratos = [c["method"] for c in calls if c["url"].split("?")[0] == KRATOS_URL]
                    if status != 200 or asked_identity(calls) != [expected] or kratos != ["GET"] * asks_kratos:
                        out.append(f"{method} {path} with {what} is {status} having asked {calls}, not 200 having asked the identity service {expected}")
                        continue
                    token, head, claims = claims_of(headers)
                    if not token or (head.get("alg"), head.get("kid"), claims.get("iss"), claims.get("aud"), claims.get("sub"), claims.get("tenant")) != (
                        "RS256", LAST["kid"], ISSUER, [IDENTITY_PRODUCT], PERSON, tenant,
                    ) or not verifies(token, LAST):
                        out.append(f"{method} {path} with {what} becomes {head} {claims}, not the door's token for {IDENTITY_PRODUCT} alone, of {PERSON} in the tenant {tenant!r}")
                        continue
                    held = {}
                    if INVITATION in paths or ACCEPT in paths:
                        session = re.search(rf"{SESSION_COOKIE}=(\w+)", sent["Cookie"]).group(1)
                        held = {"verifiable_addresses": [] if SESSIONS[session] in (None, ...) else SESSIONS[session]}
                    if {k: v for k, v in claims.items() if k not in CLAIMED} != held:
                        out.append(f"{method} {path} with {what} claims {claims}, beside {sorted(CLAIMED)} not {held} alone")
        for path, origin in [(p, o) for p in BY_SESSION["POST"] for o in OTHER_ORIGINS]:
            from_there = {} if origin is None else {"Origin": origin}
            (status, headers), calls = decide("POST", path, dict(from_there, Cookie=SESSION, Accept="text/html"))
            asked = [(a.get("origin"), a.get("cookie")) for a in asked_identity(calls)]
            if status != 403 or asked != [(origin or "", True)] or "location" in headers or "authorization" in headers:
                out.append(f"POST {path} with a session from the origin {origin} is {status} {headers}, having asked the identity service {asked}, not 403")

        out += check_console(decide, bearer)

        # The same person's token at chug.chug.gy, in the same process, is
        # that product's and not this one's.
        (_, headers), _ = decide("GET", MACHINES, bearer, host=HOST)
        chug_token, _, claims = claims_of(headers)
        if (claims or {}).get("aud") != [PRODUCT]:
            out.append(f"the same person's token at {HOST} is for {(claims or {}).get('aud')}, not {PRODUCT}")

        # Refused by the identity service: 403.
        for method, path, what, sent in (
            *((m, f"/v1/tenants/{REFUSED_TENANT}/machines", "Hydra's token", bearer) for m in ("GET", "POST")),
            ("POST", REFUSED_END, "Hydra's token", bearer),
            ("POST", REFUSED_END, "the console's session", console),
            *((m, p, w, s) for m, p in (("GET", REFUSED_INVITATIONS), ("POST", REFUSED_INVITATIONS), ("POST", REFUSED_CANCEL))
              for w, s in (("Hydra's token", bearer), ("the console's session", console))),
        ):
            (status, headers), calls = decide(method, path, dict(sent, Accept="text/html"))
            if status != 403 or [a.get("tenant") for a in asked_identity(calls)] != [REFUSED_TENANT] or "location" in headers:
                out.append(f"{method} {path} with {what} at a tenant the identity service refuses is {status}, having asked it {asked_identity(calls)}, not 403")

        # 401 in JSON, a browser's too, asking no one but Hydra for its keys.
        def carrying(token):
            return {"Authorization": f"Bearer {token}"}

        refused = {
            "nothing": {},
            "a session cookie alone": {"Cookie": SESSION, "Origin": IDENTITY_PRODUCT},
            "the console's session": {"Cookie": SESSION, "Origin": PRODUCT},
            "Hydra's token in a cookie": {"Cookie": f"{SESSION}; access_token={access_token()}"},
            "an ID token": carrying(access_token(aud=["chug"], scp=None, at_hash="x")),
            "a token for another audience": carrying(access_token(aud=["https://app.chug.gy/api"])),
            "a token for this product and not the door": carrying(access_token(aud=[IDENTITY_PRODUCT])),
            "an expired token": carrying(access_token(exp=int(time.time()) - 600, iat=int(time.time()) - 1500, nbf=int(time.time()) - 1500)),
            "another key's": carrying(access_token(STRANGER_KEY)),
        }
        if door_token:
            refused["the door's own, sent back"] = carrying(door_token)
        if chug_token:
            refused["the door's own for chug.chug.gy"] = carrying(chug_token)
        # What takes a session is asked with a dead one in its place, of which
        # Kratos is asked; and an invitation refuses Hydra's token too.
        dead = {"a session that has ended": {"Cookie": f"{SESSION_COOKIE}=dead", "Origin": PRODUCT}}
        by_session = {k: v for k, v in refused.items() if "Cookie" not in v} | dead
        for what, sent, method, path in [
            (w, s, m, p) for w, s in refused.items() for m, p in (("GET", MACHINES), ("POST", MACHINES), ("POST", f"{MACHINES}/a-1/end"))
        ] + [(w, s, m, p) for w, s in by_session.items() for m, ps in BY_SESSION.items() for p in ps] + [
            ("Hydra's token", bearer, m, p) for m, p in INVITEDS
        ]:
            for accept in ("text/html", "application/json"):
                (status, headers), calls = decide(method, path, dict(sent, Accept=accept))
                asked = [c for c in calls if c["url"] != HYDRA_KEYS_URL and not (what in dead and c["url"].split("?")[0] == KRATOS_URL)]
                if status != 401 or asked or "location" in headers or not headers.get("content-type", "").startswith("application/json"):
                    out.append(f"{method} {path} carrying {what}, accepting {accept}, is {status} {headers} having asked {asked}, not 401 in JSON asking no one but Hydra for its keys")

        # No rule: 404 asking no one, with a token or a session that would be
        # taken.
        unmatched = [("GET", p, IDENTITY_HOST) for p in UNMATCHED] + [("POST", p, IDENTITY_HOST) for p in UNMATCHED]
        unmatched += [(m, p, IDENTITY_HOST) for m in ("DELETE", "PATCH", "PUT", "HEAD", "OPTIONS") for p in (MACHINES, f"{MACHINES}/a-1")]
        unmatched += [(m, TENANTS, IDENTITY_HOST) for m in ("PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")]
        unmatched += [(m, END, IDENTITY_HOST) for m in ("GET", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")]
        unmatched += [(m, INVITATIONS, IDENTITY_HOST) for m in ("PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")]
        unmatched += [(m, p, IDENTITY_HOST) for m in ("GET", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS") for p in (CANCEL, ACCEPT)]
        unmatched += [(m, p, IDENTITY_HOST) for m in ("PUT", "PATCH", "DELETE", "OPTIONS") for p in (CONSOLE, f"{CONSOLE}/x")]
        unmatched += [(m, INVITATION, IDENTITY_HOST) for m in ("POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")]
        unmatched += [(m, p, h) for m, p in (("GET", MACHINES), ("GET", TENANTS), ("GET", CONSOLE), ("POST", END), *OWNERS, *INVITEDS) for h in ("identityxchug.gy", "xidentity.chug.gy", "identity.chug.gy.example.com", "app.chug.gy")]
        for method, path, host in unmatched:
            for sent in (bearer, {"Cookie": SESSION, "Origin": PRODUCT}):
                (status, _), calls = decide(method, path, sent, host=host)
                if status != 404 or calls:
                    out.append(f"{method} {host}{path} is {status} having asked {calls}, not 404")
    finally:
        running.close()
    return out


class Service(BaseHTTPRequestHandler):
    """The identity service as Traefik reaches it: every request is recorded."""

    received = []

    def log_message(self, *args):
        pass

    def answer(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        Service.received.append((self.command, self.path, {k.lower(): v for k, v in self.headers.items()}))
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(b"{}")

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = answer


class Front:
    """Traefik run on a namespace's Ingresses, identity.chug.gy's or
    chug.chug.gy's, as a view renders them: the host and paths, and the
    Middlewares each names in the order it names them, the door's asked at
    `door_port` and the service's at `service_port`."""

    def __init__(self, view, door_port, service_port, label, namespace="identity"):
        directory = WORK / label
        directory.mkdir(parents=True, exist_ok=True)
        named = {f"{d['metadata']['namespace']}-{d['metadata']['name']}@kubernetescrd": d for d in view.of("Middleware")}
        routers, middlewares = {}, {}
        for ingress in view.of("Ingress", namespace):
            (rule,) = ingress["spec"]["rules"]
            chain = []
            for reference in dig(ingress, "metadata", "annotations", MIDDLEWARES).split(","):
                spec = copy.deepcopy(named[reference]["spec"])
                if "forwardAuth" in spec:
                    asked = urllib.parse.urlsplit(spec["forwardAuth"]["address"])
                    spec["forwardAuth"]["address"] = f"http://127.0.0.1:{door_port}{asked.path}"
                chain.append(reference.split("@")[0])
                middlewares[chain[-1]] = spec
            for path in rule["http"]["paths"]:
                routers[f"identity{path['path'].replace('/', '-')}"] = {
                    "rule": f"Host(`{rule['host']}`) && PathPrefix(`{path['path']}`)", "service": "identity", "middlewares": chain,
                }
        self.port = free_port()
        (directory / "routes.yaml").write_text(yaml.safe_dump({"http": {
            "routers": {
                **routers,
                "ready": {"rule": "Host(`ready.invalid`)", "service": "ping@internal"},
            },
            "middlewares": middlewares,
            "services": {"identity": {"loadBalancer": {"servers": [{"url": f"http://127.0.0.1:{service_port}"}]}}},
        }}))
        self.log = open(directory / "traefik.log", "w")
        self.process = subprocess.Popen(
            [
                TRAEFIK_BINARY, f"--entrypoints.web.address=127.0.0.1:{self.port}", f"--providers.file.filename={directory / 'routes.yaml'}",
                "--ping=true", "--ping.manualrouting=true", "--global.checknewversion=false", "--global.sendanonymoususage=false",
            ],
            stdout=self.log, stderr=subprocess.STDOUT, cwd=directory, env={"HOME": str(directory)},
        )
        for _ in range(300):
            try:
                if self.ask("GET", "/ping", host="ready.invalid")[0] == 200:
                    return
            except OSError:
                pass
            if self.process.poll() is not None:
                break
            time.sleep(0.1)
        self.close()
        raise Refused(f"Traefik did not start on the route ({label}): {(directory / 'traefik.log').read_text()[-2000:]}")

    def ask(self, method, path, headers=None, host=IDENTITY_HOST):
        """(status, headers) a client is answered; a header sent twice is both."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request(method, path, body=b"{}" if method == "POST" else None, headers=dict(headers or {}, Host=host))
        response = connection.getresponse()
        response.read()
        connection.close()
        answered = {}
        for key, value in response.getheaders():
            answered.setdefault(key.lower(), []).append(value)
        return response.status, {k: ", ".join(v) for k, v in answered.items()}

    def close(self):
        # It holds nothing to finish, and drains for a second and more if asked.
        self.process.kill()
        self.process.wait(timeout=10)
        self.log.close()


ALLOW_ORIGIN, ALLOW_CREDENTIALS = "access-control-allow-origin", "access-control-allow-credentials"
OTHER_ORIGINS = (
    "https://evil.example", OTHER_PRODUCT, "https://app.chug.gy", IDENTITY_PRODUCT, "http://chug.chug.gy", f"{PRODUCT}:8443", f"{PRODUCT}.example.com",
    "https://xchug.chug.gy", "https://chugxchug.gy", "null", None,
)
# And at /console, whose own pages' origin is identity.chug.gy.
CONSOLE_OTHER_ORIGINS = (PRODUCT, *(o for o in OTHER_ORIGINS if o != IDENTITY_PRODUCT))
JSON_BODY = {"Content-Type": "application/json"}


def preflight(method, header=None):
    return {"Access-Control-Request-Method": method} | ({"Access-Control-Request-Headers": header} if header else {})


def permitted(answered, method, header):
    """Whether a preflight's answer names the console, the method and the
    headers asked for, as its browser reads it."""
    def listed(key):
        return {v.strip() for v in answered.get(key, "").split(",")}

    asked = {h.lower() for h in header.split(",")} if header else set()
    return (
        (answered.get(ALLOW_ORIGIN), answered.get(ALLOW_CREDENTIALS)) == (PRODUCT, "true")
        and method in listed("access-control-allow-methods")
        and asked <= {h.lower() for h in listed("access-control-allow-headers")}
    )


def check_front(view, door_port, service_port, label):
    """identity.chug.gy's Middlewares, run in Traefik before the rules."""
    out = []
    try:
        running = Front(view, door_port, service_port, label)
    except Refused as error:
        return [str(error)]

    def ask(method, path, headers=None):
        Service.received.clear()
        (status, answered), calls = calls_during(lambda: running.ask(method, path, headers))
        return status, answered, calls, list(Service.received)

    def readable(answered):
        vary = [v.strip().lower() for v in answered.get("vary", "").split(",")]
        return (answered.get(ALLOW_ORIGIN), answered.get(ALLOW_CREDENTIALS)) == (PRODUCT, "true") and "origin" in vary

    try:
        # The console's page reads its answer, which is the service's to the
        # door's token, and the door's refusals.
        def signed(received):
            return [(m, p, "cookie" in h, (claims_of(h)[2] or {}).get("aud")) for m, p, h in received]

        for method, path in [(m, p) for m, ps in BY_SESSION.items() for p in ps]:
            body = JSON_BODY if method == "POST" else {}
            status, answered, _, received = ask(method, path, dict(body, Cookie=SESSION, Origin=PRODUCT))
            if status != 200 or not readable(answered):
                out.append(f"the console's {method} of {path} with a session is {status} {answered}, not 200 it may read")
            if signed(received) != [(method, path, False, [IDENTITY_PRODUCT])]:
                out.append(f"the console's {method} of {path} with a session reaches the service as {received}, not with the door's token and no cookie")
            elif (claims_of(received[0][2])[2]).get("verifiable_addresses") != ([PROVEN] if (method, path) in INVITEDS else None):
                out.append(f"the console's {method} of {path} with a session tells the service its addresses are {claims_of(received[0][2])[2].get('verifiable_addresses')}")
        # The identity service never refuses the console's own origin at
        # /v1/tenants, so the 403 is a tenant's it refuses.
        bearer = {"Authorization": f"Bearer {access_token()}"}
        ended = {"Cookie": f"{SESSION_COOKIE}=dead"}
        for method, path, what, sent, wanted in (
            *((m, p, w, s, 401) for m, ps in BY_SESSION.items() for p in ps for w, s in (("nothing", {}), ("an ended session", ended))),
            *((m, TENANTS, "a session", {"Cookie": SESSION}, 404) for m in ("PUT", "PATCH", "DELETE")),
            ("POST", f"/v1/tenants/{REFUSED_TENANT}/machines", "Hydra's token", bearer, 403),
            *((m, p, "Hydra's token", bearer, 401) for m, p in INVITEDS),
            *((m, p, "a session", {"Cookie": SESSION}, 403) for m, p in (
                ("POST", REFUSED_END), ("GET", REFUSED_INVITATIONS), ("POST", REFUSED_INVITATIONS), ("POST", REFUSED_CANCEL))),
            *((m, END, "a session", {"Cookie": SESSION}, 404) for m in ("GET", "PUT", "PATCH", "DELETE")),
        ):
            status, answered, _, received = ask(method, path, dict(sent, Origin=PRODUCT))
            if status != wanted or not readable(answered) or received:
                out.append(f"the console's {method} of {path} carrying {what} is {status} {answered}, not {wanted} it may read")

        # The CLI's: no cookie and no origin.
        for path in (TENANTS, END, INVITATIONS, CANCEL):
            status, _, _, received = ask("POST", path, dict(JSON_BODY, **bearer))
            if status != 200 or signed(received) != [("POST", path, False, [IDENTITY_PRODUCT])]:
                out.append(f"the CLI's POST of {path} is {status} and reaches the service as {received}, not with the door's token")

        # Its preflight: Traefik's own answer, for GET and POST and the one
        # header alone.
        for path, (method, header, wanted) in [(p, asking) for p in (TENANTS, INVITATIONS, CANCEL, INVITATION, ACCEPT) for asking in (
            ("GET", None, True), ("POST", "content-type", True),
            *((m, "content-type", False) for m in ("PUT", "PATCH", "DELETE")),
            *(("POST", h, False) for h in ("authorization", "x-other", "content-type,x-other")),
        )]:
            status, answered, calls, received = ask("OPTIONS", path, dict(preflight(method, header), Origin=PRODUCT))
            if status != 200 or permitted(answered, method, header) != wanted or calls or received:
                out.append(f"the console's preflight for {method} with {header} is {status} {answered} at {path} having asked {calls} and {received}, not one that {'allows' if wanted else 'refuses'} it asking no one")

        # Any other origin's page reads nothing, and its POST with a session
        # goes no further than the door.
        for origin in OTHER_ORIGINS:
            from_there = {} if origin is None else {"Origin": origin}
            for method, path, sent in (
                *(("GET", p, {"Cookie": SESSION}) for p in BY_SESSION["GET"]), ("GET", TENANTS, {}),
                *(("POST", p, dict(JSON_BODY, Cookie=SESSION)) for p in BY_SESSION["POST"]),
                *(("OPTIONS", p, preflight("GET")) for p in BY_SESSION["GET"]),
                *(("OPTIONS", p, preflight("POST", "content-type")) for p in BY_SESSION["POST"]),
            ):
                status, answered, _, received = ask(method, path, dict(sent, **from_there))
                if ALLOW_ORIGIN in answered:
                    out.append(f"{method} {path} from the origin {origin} is {status} {answered}, which allows an origin")
                if method == "POST" and (status != 403 or received):
                    out.append(f"POST {path} with a session from the origin {origin} is {status} and reaches the service as {received}, not 403 before it")
                if method != "OPTIONS" and "origin" not in answered.get("vary", "").lower():
                    out.append(f"{method} {path} from the origin {origin} is {status} {answered}, which does not vary by origin")

        # With a session alone, the service is sent BY_SESSION's paths, each by
        # its methods, and no other, however the path is spelt. Traefik decodes
        # an escape that needs none, and resolves an encoded dot segment,
        # before the door.
        spellings = dict.fromkeys(s for ps in BY_SESSION.values() for spelt_so in ps.values() for s in spelt_so)
        for path in [*spellings, *(p for p in UNMATCHED if p != CONSOLE_ENCODED), MACHINES, f"{MACHINES}/a-1", *RESOLVED]:
            for method, taken in BY_SESSION.items():
                status, _, _, received = ask(method, path, {"Cookie": SESSION, "Origin": PRODUCT})
                sent = [p.split("?")[0] for _, p, _ in received]
                due = any(path in spelt_so for spelt_so in taken.values())
                if sent not in ([], *([p + slash] for p in taken for slash in ("", "/"))) or (due and not sent):
                    out.append(f"{method} {path} with a session is {status}, and the service is sent {received}")

        # /console: its own pages' and no other origin's.
        for method, path, origin in [(m, p, o) for m in ("GET", "HEAD", "POST") for p in (*CONSOLE_PATHS, CONSOLE_ENCODED) for o in (IDENTITY_PRODUCT, *CONSOLE_OTHER_ORIGINS)]:
            sent = dict({} if origin is None else {"Origin": origin}, Cookie=SESSION)
            status, answered, _, received = ask(method, path, sent)
            let = method != "POST" or origin == IDENTITY_PRODUCT
            reached = [(m, p == CONSOLE or p.startswith((f"{CONSOLE}/", f"{CONSOLE}?")), c, a) for m, p, c, a in signed(received)]
            if status != (200 if let else 403) or reached != ([(method, True, False, [IDENTITY_PRODUCT])] if let else []):
                out.append(f"{method} {path} with a session from the origin {origin} is {status} and reaches the service as {received}")
            if ALLOW_ORIGIN in answered or ALLOW_CREDENTIALS in answered:
                out.append(f"{method} {path} from the origin {origin} is {status} {answered}, which allows an origin")
        for method in ("GET", "POST"):
            status, answered, _, received = ask("OPTIONS", CONSOLE, dict(preflight(method), Origin=PRODUCT))
            if status != 404 or ALLOW_ORIGIN in answered or received:
                out.append(f"a preflight for {method} of {CONSOLE} from {PRODUCT} is {status} {answered}, not 404")
        for what, sent in (("nothing", {}), ("Hydra's token", bearer)):
            for accept, wanted in (("text/html", (302, CONSOLE_SIGN_IN)), ("application/json", (401, None))):
                status, answered, _, received = ask("GET", CONSOLE, dict(sent, Accept=accept))
                if (status, answered.get("location")) != wanted or received:
                    out.append(f"GET {CONSOLE} carrying {what}, accepting {accept}, is {status} {answered}, not {wanted}")
    finally:
        running.close()
    return out


LINKED = "3f0c2b7e-5a41-4d0e-9c86-0b1f2a7d9e54"
LINK = f"/invitations/{LINKED}"
LINK_SIGN_IN = f"{SIGN_IN}?return_to={urllib.parse.quote(f'{PRODUCT}/#/invitations/{LINKED}', safe='')}"
# Paths that are not the link, which the door is asked of.
NOT_LINKS = (
    "/", "/invitations", "/invitations/", "/invitations/x", f"{LINK}/", f"{LINK}/x", f"{LINK}0", f"/x{LINK}", LINK.upper(),
    f"/invitations/{LINKED.upper()}", f"/v1/tenants/{ALLOWED_TENANT}{LINK}", f"/?to={PRODUCT}{LINK}",
)


def check_link(view, door_port, service_port, label):
    """An invitation's mailed link at chug.chug.gy, run in Traefik before the
    door, and what is not one."""
    out = []
    try:
        running = Front(view, door_port, service_port, label, "chug")
    except Refused as error:
        return [str(error)]

    def ask(method, path, headers):
        Service.received.clear()
        (status, answered), calls = calls_during(lambda: running.ask(method, path, headers, HOST))
        return status, answered.get("location"), calls, list(Service.received)

    page = {"Accept": "text/html"}
    try:
        for method, path, (what, sent) in [
            (m, p, s) for m in ("GET", "HEAD") for p in (LINK, f"{LINK}?utm=a&b=%2F") for s in (("nothing", {}), ("a session", {"Cookie": SESSION}))
        ]:
            status, location, calls, received = ask(method, path, dict(page, **sent))
            # Traefik redirects a GET by 302, and any other method by 307.
            wanted = 302 if method == "GET" else 307
            if (status, location) != (wanted, LINK_SIGN_IN) or calls or received:
                out.append(f"{method} {path} with {what} is {status} to {location} having asked {calls} and {received}, not {wanted} to {LINK_SIGN_IN} asking no one")
        for path in NOT_LINKS:
            status, location, _, received = ask("GET", path, page)
            if (status, location) != (302, f"{SIGN_IN}?return_to={urllib.parse.quote(PRODUCT + '/', safe='')}") or received:
                out.append(f"GET {path} with nothing is {status} to {location}, not the door's redirect")
            status, location, calls, received = ask("GET", path, dict(page, Cookie=SESSION))
            if status != 200 or not calls or len(received) != 1:
                out.append(f"GET {path} with a session is {status} to {location} and reaches the server as {received}, not through the door")
    finally:
        running.close()
    return out


failures += [f"{HOST}, run: {f}" for f in check_door(CONFIG, RULES_LIST, "door")]
failures += [f"identity.chug.gy, run: {f}" for f in check_identity(CONFIG, RULES_LIST, "identity")]


def with_rules(change):
    rules = copy.deepcopy(RULES_LIST)
    change(rules)
    return rules


def with_config(change):
    config = copy.deepcopy(CONFIG)
    change(config)
    return config


def unseen(wanted, found):
    """Those of the wanted findings, one or several, that are not found."""
    return [w for w in ([wanted] if isinstance(wanted, str) else wanted) if not any(w in f for f in found)]


# Each with a finding it must be refused by, or several, so that none is
# refused by an Oathkeeper that did not start.
RUN_BREAKAGES = [
    ("chug-page let through by `allow`", "a page is", CONFIG,
     with_rules(lambda r: [x.update(authorizer={"handler": "allow"}) for x in r if x["id"] == "chug-page"])),
    ("chug-files answering POST", "POST /files/app.js without a session is 200", CONFIG,
     with_rules(lambda r: [x["match"]["methods"].append("POST") for x in r if x["id"] == "chug-files"])),
    ("chug-files matching any host", f"{OTHER_HOST}/files/app.js is 200", CONFIG,
     with_rules(lambda r: [retext("match", HOST, "<[^/]+>")(x) for x in r if x["id"] == "chug-files"])),
    ("Hydra's token for the product's audience, so the door's own is taken", "Hydra's access token at",
     with_config(lambda c: c["authenticators"]["jwt"]["config"].update(target_audience=[PRODUCT])), RULES_LIST),
    ("jwt trusting the issuer of any audience", "the door's own, sent back at",
     with_config(lambda c: c["authenticators"]["jwt"]["config"].pop("target_audience")), RULES_LIST),
    ("chug-tenant without Hydra's token", "Hydra's access token at /v1/tenants/", CONFIG,
     with_rules(lambda r: [x.update(authenticators=[{"handler": "cookie_session"}]) for x in r if x["id"] == "chug-tenant"])),
    ("chug-sign-in matching any tenant path", "GET /v1/tenants/x/sign-in/invitations without a session is", CONFIG,
     with_rules(lambda r: [x["match"].update(url=f"http<s?>://{HOST}/v1/tenants/<[^/?]+>/sign-in<.*>") for x in r if x["id"] == "chug-sign-in"])),
    ("chug-job-identity matching below a document", "GET /job-identity/chuggy/jwks/x without a session is", CONFIG,
     with_rules(lambda r: [x["match"].update(url=f"http<s?>://{HOST}/job-identity/<.+>") for x in r if x["id"] == "chug-job-identity"])),
    ("chug-page matching a tenant's key set too", "GET /job-identity/chuggy/jwks without a session is 500", CONFIG,
     with_rules(lambda r: [x["match"].update(url=x["match"]["url"].replace("|jwks)$", ")$")) for x in r if x["id"] == "chug-page"])),
    ("the session asked by the caller's method", "a DELETE is",
     with_config(lambda c: c["authenticators"]["cookie_session"]["config"].pop("force_method")), RULES_LIST),
    ("chug-page signing for next.chug.gy", "/runs/new becomes", CONFIG,
     with_rules(lambda r: [retext("mutators", PRODUCT, OTHER_PRODUCT)(x) for x in r if x["id"] == "chug-page"])),
    ("chug-tenant sending a browser back to next.chug.gy", "a browser without a session", CONFIG,
     with_rules(lambda r: [retext("errors", HOST, OTHER_HOST)(x) for x in r if x["id"] == "chug-tenant"])),
]
for breakage, wanted, config, rules in RUN_BREAKAGES:
    found = check_door(config, rules, "chug-" + re.sub(r"[^a-z]+", "-", breakage.lower()))
    if not any(wanted in f for f in found):
        failures.append(f"{HOST}, run: the broken copy `{breakage}` is not refused for {wanted!r}: {found[:3]}")
IDENTITY_RUN_BREAKAGES = [
    ("a session let through", ("a session cookie alone", *(f"{m} {MACHINES} carrying the console's session" for m in ("GET", "POST"))), CONFIG,
     with_rules(on_identity(lambda x: x["authenticators"].append({"handler": "cookie_session"})))),
    ("everyone let through by `allow`", "the identity service refuses is 200", CONFIG,
     with_rules(on_identity(lambda x: x.update(authorizer={"handler": "allow"}, mutators=[{"handler": "noop"}])))),
    ("the product asked of chug's", "with Hydra's token is 200", CONFIG,
     with_rules(on_identity(retext("authorizer", IDENTITY_PRODUCT, PRODUCT)))),
    ("the token signed for chug.chug.gy too", "with Hydra's token becomes", CONFIG,
     with_rules(on_identity(retext("mutators", f'"{IDENTITY_PRODUCT}"', f'"{IDENTITY_PRODUCT}","{PRODUCT}"')))),
    ("a browser sent to sign in", "is 302", CONFIG,
     with_rules(on_identity(lambda x: x.update(errors=[{"handler": "redirect"}])))),
    ("DELETE answered", f"DELETE {IDENTITY_HOST}{MACHINES} is 200", CONFIG,
     with_rules(on_identity(lambda x: x["match"]["methods"].append("DELETE")))),
    ("PATCH answered", f"PATCH {IDENTITY_HOST}{MACHINES} is 200", CONFIG,
     with_rules(on_identity(lambda x: x["match"]["methods"].append("PATCH")))),
    ("any path beginning /machines", "/v1/tenants/x/machinesx is", CONFIG,
     with_rules(on_identity(retext("match", "<(/[A-Za-z0-9._~-]+)*>", "<.*>")))),
    ("an encoded character below /machines", "/v1/tenants/x/machines/%2F is", CONFIG,
     with_rules(on_identity(retext("match", "<(/[A-Za-z0-9._~-]+)*>", "<(/.+)?>")))),
    ("an encoded character in the tenant", "/v1/tenants/a%2Fb/machines is", CONFIG,
     with_rules(on_identity(retext("match", "<[a-z0-9-]+>", "<[^/]+>")))),
    ("every path of a tenant", "/v1/tenants/x/people is", CONFIG,
     with_rules(on_identity(retext("match", "/machines<", "/<[a-z]+><")))),
    ("every path of the host", "/check is", CONFIG,
     with_rules(on_identity(retext("match", "/v1/tenants/<[a-z0-9-]+>/machines<(/[A-Za-z0-9._~-]+)*>", "/<.*>")))),
    ("any host", "xidentity.chug.gy", CONFIG,
     with_rules(on_identity(retext("match", IDENTITY_HOST, "<[^/]+>")))),
    ("Hydra's token of any audience", "the door's own, sent back",
     with_config(lambda c: c["authenticators"]["jwt"]["config"].pop("target_audience")), RULES_LIST),
    ("no rule for /v1/tenants", f"GET {TENANTS} with a session is 404", CONFIG,
     with_rules(lambda r: r.pop([x["id"] for x in r].index(TENANTS_RULE)))),
    ("/v1/tenants by Hydra's token alone", f"GET {TENANTS} with a session is 401", CONFIG,
     with_rules(on_tenants(lambda x: x["authenticators"].pop()))),
    ("/v1/tenants by a session alone", f"GET {TENANTS} with Hydra's token is 401", CONFIG,
     with_rules(on_tenants(lambda x: x["authenticators"].pop(0)))),
    ("/v1/tenants to anyone", (f"GET {TENANTS} carrying nothing", f"POST {TENANTS} carrying nothing"), CONFIG,
     with_rules(on_tenants(lambda x: x["authenticators"].append({"handler": "noop"})))),
    ("/v1/tenants asked of the product identity.chug.gy",
     (f"POST {TENANTS} with a session from the console is 403", f"POST {TENANTS} with a session from the origin {IDENTITY_PRODUCT} is 200"), CONFIG,
     with_rules(on_tenants(retext("authorizer", PRODUCT, IDENTITY_PRODUCT)))),
    ("/v1/tenants not telling of a cookie", [f"POST {TENANTS} with a session from the origin {o} is 200" for o in OTHER_ORIGINS], CONFIG,
     with_rules(on_tenants(retext("authorizer", '{{ ne (.MatchContext.Header.Get "Cookie") "" }}', "false")))),
    ("/v1/tenants by GET alone", (f"POST {TENANTS} with Hydra's token is 404", f"POST {TENANTS} with a session from the console is 404"), CONFIG,
     with_rules(on_tenants(lambda x: x["match"]["methods"].remove("POST")))),
    ("/v1/tenants asked of a tenant", f"GET {TENANTS} with a session is 200", CONFIG,
     with_rules(on_tenants(retext("authorizer", '"tenant":""', f'"tenant":"{ALLOWED_TENANT}"')))),
    ("/v1/tenants signed for chug.chug.gy too",
     (f"GET {TENANTS} with a session becomes", f"POST {TENANTS} with a session from the console becomes", f"POST {TENANTS} with Hydra's token becomes"), CONFIG,
     with_rules(on_tenants(retext("mutators", f'"{IDENTITY_PRODUCT}"', f'"{IDENTITY_PRODUCT}","{PRODUCT}"')))),
    ("a browser at /v1/tenants sent to sign in", "accepting text/html, is 302", CONFIG,
     with_rules(on_tenants(lambda x: x.update(errors=[{"handler": "redirect"}])))),
    *((f"{method} of /v1/tenants answered", f"{method} {IDENTITY_HOST}{TENANTS} is 200", CONFIG,
       with_rules(on_tenants(lambda x, method=method: x["match"]["methods"].append(method)))) for method in ("PUT", "PATCH", "DELETE")),
    ("what is below /v1/tenants", f"GET {IDENTITY_HOST}{TENANTS}/x is 200", CONFIG,
     with_rules(on_tenants(retext("match", TENANTS, f"{TENANTS}<(/.*)?>")))),
    ("any path beginning /v1/tenants", f"GET {IDENTITY_HOST}{TENANTS}x is 200", CONFIG,
     with_rules(on_tenants(retext("match", TENANTS, f"{TENANTS}<[^/]*>")))),
    ("no rule for a tenant's end", f"POST {END} with a session from the console is 404", CONFIG,
     with_rules(lambda r: r.pop([x["id"] for x in r].index(END_RULE)))),
    ("a tenant's end on any host", f"POST xidentity.chug.gy{END} is 403", CONFIG,
     with_rules(on_end(retext("match", IDENTITY_HOST, "<[^/]+>")))),
    ("a tenant's end on another host", (f"POST {END} with a session from the console is 404", f"POST app.chug.gy{END} is 200"), CONFIG,
     with_rules(on_end(retext("match", IDENTITY_HOST, "app.chug.gy")))),
    ("what is below a tenant's end", f"POST {IDENTITY_HOST}{END}/now is 200", CONFIG,
     with_rules(on_end(retext("match", "/end", "/end<(/.*)?>")))),
    ("any path beginning a tenant's end", f"POST {IDENTITY_HOST}{END}ed is 200", CONFIG,
     with_rules(on_end(retext("match", "/end", "/end<[^/]*>")))),
    ("what is beside a tenant's end, its machines matching two rules", (f"POST {IDENTITY_HOST}/v1/tenants/x/people is 403", f"POST {MACHINES} with Hydra's token is 500"), CONFIG,
     with_rules(on_end(retext("match", "/end", "/<[a-z]+>")))),
    ("a machine's end taken for a tenant's", f"POST {MACHINES}/a-1/end with Hydra's token is 500", CONFIG,
     with_rules(on_end(retext("match", "<[a-z0-9-]+>", "<.+>")))),
    ("an encoded character in the tenant ended", "/v1/tenants/a%2Fb/end is", CONFIG,
     with_rules(on_end(retext("match", "<[a-z0-9-]+>", "<[^/]+>")))),
    ("GET of a tenant's end answered", f"GET {IDENTITY_HOST}{END} is 200", CONFIG,
     with_rules(on_end(lambda x: x["match"]["methods"].append("GET")))),
    ("a tenant's end by Hydra's token alone", f"POST {END} with a session from the console is 401", CONFIG,
     with_rules(on_end(lambda x: x["authenticators"].pop()))),
    ("a tenant's end by a session alone", f"POST {END} with Hydra's token is 401", CONFIG,
     with_rules(on_end(lambda x: x["authenticators"].pop(0)))),
    ("a tenant's end to anyone", f"POST {END} carrying nothing", CONFIG,
     with_rules(on_end(lambda x: x["authenticators"].append({"handler": "noop"})))),
    ("a tenant's end let through by `allow`", [f"POST {REFUSED_END} with {w} at a tenant the identity service refuses is 200" for w in ("Hydra's token", "the console's session")], CONFIG,
     with_rules(on_end(lambda x: x.update(authorizer={"handler": "allow"}, mutators=[{"handler": "noop"}])))),
    ("a tenant's end asked of no tenant", (f"POST {END} with Hydra's token is 200", f"POST {END} with a session from the console is 200"), CONFIG,
     with_rules(on_end(retext("authorizer", PATH_TENANT, '"tenant":"",')))),
    ("a tenant's end asked of the product identity.chug.gy", (f"POST {END} with a session from the console is 403", f"POST {END} with a session from the origin {IDENTITY_PRODUCT} is 200"), CONFIG,
     with_rules(on_end(retext("authorizer", PRODUCT, IDENTITY_PRODUCT)))),
    ("a tenant's end not telling of a cookie", [f"POST {END} with a session from the origin {o} is 200" for o in OTHER_ORIGINS], CONFIG,
     with_rules(on_end(retext("authorizer", '{{ ne (.MatchContext.Header.Get "Cookie") "" }}', "false")))),
    ("a tenant's end signed for chug.chug.gy too", (f"POST {END} with a session from the console becomes", f"POST {END} with Hydra's token becomes"), CONFIG,
     with_rules(on_end(retext("mutators", f'"{IDENTITY_PRODUCT}"', f'"{IDENTITY_PRODUCT}","{PRODUCT}"')))),
    ("a browser at a tenant's end sent to sign in", f"POST {END} carrying nothing, accepting text/html, is 302", CONFIG,
     with_rules(on_end(lambda x: x.update(errors=[{"handler": "redirect"}])))),
    *((f"no {rule}", f"{method} {path} with a session from the console is 404", CONFIG, with_rules(without(rule)))
      for rule, method, path in ((INVITATIONS_RULE, "GET", INVITATIONS), (CANCEL_RULE, "POST", CANCEL), (INVITATION_RULE, "GET", INVITATION), (ACCEPT_RULE, "POST", ACCEPT))),
    *((f"{rule} not telling of a cookie", [f"POST {path} with a session from the origin {o} is 200" for o in OTHER_ORIGINS], CONFIG,
       with_rules(on_rule(rule, retext("authorizer", '{{ ne (.MatchContext.Header.Get "Cookie") "" }}', "false"))))
      for rule, path in ((INVITATIONS_RULE, INVITATIONS), (CANCEL_RULE, CANCEL), (ACCEPT_RULE, ACCEPT))),
    *((f"{rule} asked of no tenant", (f"POST {path} with Hydra's token is", f"POST {refused} with Hydra's token at a tenant the identity service refuses is 200"), CONFIG,
       with_rules(on_rule(rule, retext("authorizer", PATH_TENANT, NO_TENANT))))
      for rule, path, refused in ((INVITATIONS_RULE, INVITATIONS, REFUSED_INVITATIONS), (CANCEL_RULE, CANCEL, REFUSED_CANCEL))),
    ("an invitation of any id", f"GET {IDENTITY_HOST}/v1/invitations/x is", CONFIG,
     with_rules(on_rule(INVITATION_RULE, retext("match", UUID, "<[^/]+>")))),
    ("what is below an invitation, its acceptance matching two rules", f"POST {ACCEPT} with a session from the console is 500", CONFIG,
     with_rules(on_rule(INVITATION_RULE, lambda x: x["match"].update(url=x["match"]["url"] + "<(/.*)?>", methods=["GET", "POST"])))),
    *((f"{rule} by Hydra's token too", (f"{method} {path} with the console's session beside Hydra's token is 200 having asked", f"{method} {path} carrying Hydra's token"), CONFIG,
       with_rules(on_rule(rule, lambda x: x["authenticators"].insert(0, {"handler": "jwt"}))))
      for rule, method, path in ((INVITATION_RULE, "GET", INVITATION), (ACCEPT_RULE, "POST", ACCEPT))),
    ("an invitation signed no addresses", f"GET {INVITATION} with a session whose addresses are alive claims", CONFIG,
     with_rules(on_rule(INVITATION_RULE, retext("mutators", ADDRESSES, "")))),
    ("an invitation signed the addresses a client's header names", f"GET {INVITATION} with a session whose addresses are unverified claims", CONFIG,
     with_rules(on_rule(INVITATION_RULE, retext("mutators", ".Extra.identity.verifiable_addresses | default list | toJson", '.MatchContext.Header.Get "X-Verifiable-Addresses"')))),
    ("an invitation signed nothing where a session has no addresses", f"GET {INVITATION} with a session whose addresses are missing claims", CONFIG,
     with_rules(on_rule(INVITATION_RULE, retext("mutators", " | default list", "")))),
    ("an invitation signed an address as it is written", f"GET {INVITATION} with a session whose addresses are quoted is 500", CONFIG,
     with_rules(on_rule(INVITATION_RULE, retext("mutators", "{{ .Extra.identity.verifiable_addresses | default list | toJson }}",
                                                 '[{{ range .Extra.identity.verifiable_addresses }}{"value":"{{ .value }}"}{{ end }}]')))),
    ("no rule for the console", f"GET {CONSOLE} with a session is 404", CONFIG, with_rules(without(CONSOLE_RULE))),
    ("the console by Hydra's token too", f"GET {CONSOLE} carrying Hydra's token, accepting application/json, is 200", CONFIG,
     with_rules(on_console(lambda x: x["authenticators"].insert(0, {"handler": "jwt"})))),
    ("the console asked of the product chug.chug.gy", (f"POST {CONSOLE} with a session is 403", f"POST {CONSOLE} with a session from the origin {PRODUCT} is 200"), CONFIG,
     with_rules(on_console(retext("authorizer", IDENTITY_PRODUCT, PRODUCT)))),
    ("the console not telling of a cookie", [f"POST {CONSOLE} with a session from the origin {o} is 200" for o in CONSOLE_OTHER_ORIGINS], CONFIG,
     with_rules(on_console(retext("authorizer", '{{ ne (.MatchContext.Header.Get "Cookie") "" }}', "false")))),
    ("the console signed for chug.chug.gy too", f"GET {CONSOLE} with a session becomes", CONFIG,
     with_rules(on_console(retext("mutators", f'"{IDENTITY_PRODUCT}"', f'"{IDENTITY_PRODUCT}","{PRODUCT}"')))),
    ("the console's sign-in returning to chug.chug.gy", f"GET {CONSOLE} carrying nothing, accepting text/html, is 302", CONFIG,
     with_rules(on_console(lambda x: x.update(errors=[{"handler": "redirect"}])))),
    ("the console refusing a browser in JSON", f"GET {CONSOLE} carrying nothing, accepting text/html, is 401", CONFIG,
     with_rules(on_console(lambda x: x.update(errors=IN_JSON)))),
    ("the console sending what is no browser to sign in", f"GET {CONSOLE} carrying nothing, accepting application/json, is 302", CONFIG,
     with_rules(on_console(lambda x: x["errors"][0]["config"]["when"][0].pop("request")))),
    ("PUT of the console answered", f"PUT {IDENTITY_HOST}{CONSOLE} is", CONFIG,
     with_rules(on_console(added("match", "methods", "PUT")))),
    ("what is below the console not matched", f"GET {CONSOLE}/app.js with a session is 404", CONFIG,
     with_rules(on_console(retext("match", BELOW, "")))),
    ("any path beginning /console, an encoded character among them", (f"GET {IDENTITY_HOST}/consolex is 200", f"GET {IDENTITY_HOST}/console/..%2fcheck is 200"), CONFIG,
     with_rules(on_console(retext("match", BELOW, "<.*>")))),
    ("/v1/tenants signed the addresses too", f"GET {TENANTS} with a session claims", CONFIG,
     with_rules(on_tenants(retext("mutators", ANSWERED, ADDRESSES + ANSWERED)))),
]
for breakage, wanted, config, rules in IDENTITY_RUN_BREAKAGES:
    found = check_identity(config, rules, "identity-" + re.sub(r"[^a-z]+", "-", breakage.lower()))
    if unseen(wanted, found):
        failures.append(f"identity.chug.gy, run: the broken copy `{breakage}` is not refused for {unseen(wanted, found)}: {found[:3]}")

# --- the console's origin, in Traefik ------------------------------------------

RELEASE = [d for d in VIEW.of("HelmRelease") if dig(d, "spec", "chart", "spec", "chart") == "traefik"]
INSTALLED = [str(dig(d, "spec", "values", "image", "tag")).split("@")[0].removeprefix("v") for d in RELEASE]
RUN_HERE = re.search(r"^Version:\s+(\S+)$", subprocess.run([TRAEFIK_BINARY, "version"], capture_output=True, text=True, check=True).stdout, re.M).group(1)
if INSTALLED != [RUN_HERE]:
    failures.append(f"the Traefik run here is {RUN_HERE}, and the platform layer installs {INSTALLED}: tests/aks-door.nix is to fetch that one")

FRONT_BREAKAGES = [
    ("the door before the console's origin",
     (f"the console's GET of {TENANTS} carrying nothing is 401", f"the console's POST of {TENANTS} carrying nothing is 401", f"the console's POST of {REFUSED_END} carrying a session is 403"),
     lambda v: identity_annotations(v).update({MIDDLEWARES: f"{IDENTITY_REFERENCE},{ORIGIN_REFERENCE}"})),
    ("no origin allowed", ("the console's preflight for GET with None is", "the console's preflight for POST with content-type is"),
     lambda v: identity_annotations(v).update({MIDDLEWARES: IDENTITY_REFERENCE})),
    ("the door not asked", "reaches the service as",
     lambda v: identity_annotations(v).update({MIDDLEWARES: ORIGIN_REFERENCE})),
    ("any origin", "from the origin https://evil.example is 200",
     lambda v: origin_headers(v).update(accessControlAllowOriginList=["*"])),
    ("a second origin", (f"GET {TENANTS} from the origin {IDENTITY_PRODUCT} is 200", f"POST {TENANTS} from the origin {IDENTITY_PRODUCT} is 403", f"OPTIONS {TENANTS} from the origin {IDENTITY_PRODUCT} is 200"),
     lambda v: origin_headers(v)["accessControlAllowOriginList"].append(IDENTITY_PRODUCT)),
    ("every host of chug.gy's, by a pattern", f"from the origin {OTHER_PRODUCT} is 200",
     lambda v: origin_headers(v).update(accessControlAllowOriginListRegex=[r"^https://.*\.chug\.gy$"])),
    ("no credentials", f"the console's GET of {TENANTS} with a session is 200",
     lambda v: origin_headers(v).pop("accessControlAllowCredentials")),
    ("every method allowed", [f"the console's preflight for {m} with content-type is 200" for m in ("PUT", "PATCH", "DELETE")],
     lambda v: origin_headers(v).update(accessControlAllowMethods=METHODS)),
    ("GET allowed alone", "the console's preflight for POST with content-type is 200",
     lambda v: origin_headers(v)["accessControlAllowMethods"].remove("POST")),
    ("no request header allowed", "the console's preflight for POST with content-type is 200",
     lambda v: origin_headers(v).pop("accessControlAllowHeaders")),
    ("more request headers allowed", [f"the console's preflight for POST with {h} is 200" for h in ("authorization", "x-other", "content-type,x-other")],
     lambda v: origin_headers(v)["accessControlAllowHeaders"].extend(["Authorization", "X-Other"])),
    ("no Vary", "does not vary by origin",
     lambda v: origin_headers(v).pop("addVaryHeader")),
    ("no path for an invitation", (f"the console's GET of {INVITATION} with a session is 404", f"the console's POST of {ACCEPT} with a session is 404"),
     lambda v: identity_ingress(v)["spec"]["rules"][0]["http"]["paths"].pop()),
    ("/console given the orchestrator's origin", (f"GET {CONSOLE} from the origin {PRODUCT} is 200", f"a preflight for GET of {CONSOLE} from {PRODUCT} is 200"),
     lambda v: console_annotations(v).update({MIDDLEWARES: f"{ORIGIN_REFERENCE},{IDENTITY_REFERENCE}"})),
    ("/console not put to the door", f"GET {CONSOLE} carrying nothing, accepting text/html, is 200",
     lambda v: console_annotations(v).update({MIDDLEWARES: ORIGIN_REFERENCE})),
    ("no path for /console", f"GET {CONSOLE} with a session from the origin {IDENTITY_PRODUCT} is 404",
     lambda v: v.rendered["identity"].remove(v.one("Ingress", "identity", "identity-console"))),
]


def on_link(old, new):
    """Rewrites the invitation's Middleware."""
    def change(view):
        spec = view.one(*INVITATION_MIDDLEWARE)["spec"]["redirectRegex"]
        text = {k: v.replace(old, new) for k, v in spec.items()}
        assert text != spec
        spec.update(text)
    return change


LINK_BREAKAGES = [
    ("the door before the link", f"GET {LINK} with nothing is 302 to {SIGN_IN}?return_to=https%3A%2F%2Fchug.chug.gy%2F having asked",
     lambda v: chug_annotations(v).update({MIDDLEWARES: f"{REFERENCE},{INVITATION_REFERENCE}"})),
    ("the door not asked", "GET / with nothing is 200",
     lambda v: chug_annotations(v).update({MIDDLEWARES: INVITATION_REFERENCE})),
    ("https alone, which the tunnel does not reach Traefik by", f"GET {LINK} with nothing is 302", on_link("https?://chug", "https://chug")),
    ("the link returned to itself", f"GET {LINK} with nothing is 302", on_link("%2F%23%2Finvitations", "%2Finvitations")),
    ("a link with a query not taken", f"GET {LINK}?utm=a&b=%2F with nothing is 302", on_link(r"(?:\?.*)?$", "$")),
    ("no end to the link", f"GET {LINK}/x with a session is 302", on_link(r"(?:\?.*)?$", "")),
    ("no start to it", f"GET /?to={PRODUCT}{LINK} with a session is 302", on_link("^https", "https")),
    ("any id", "GET /invitations/x with a session is 302", on_link("[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", "[^/?]+")),
]
# The rules broken behind Middlewares as rendered.
FRONT_RULE_BREAKAGES = [
    ("what is below /v1/tenants let through", (f"GET {TENANTS}/x with a session is 200", f"POST {TENANTS}/x with a session is 200"),
     on_tenants(retext("match", TENANTS, f"{TENANTS}<(/.*)?>"))),
    ("/v1/tenants asked of the product identity.chug.gy",
     (f"the console's POST of {TENANTS} with a session is 403", f"POST {TENANTS} with a session from the origin {IDENTITY_PRODUCT} is 200"),
     on_tenants(retext("authorizer", PRODUCT, IDENTITY_PRODUCT))),
    ("/v1/tenants not telling of a cookie", [f"POST {TENANTS} with a session from the origin {o} is 200" for o in OTHER_ORIGINS],
     on_tenants(retext("authorizer", '{{ ne (.MatchContext.Header.Get "Cookie") "" }}', "false"))),
    ("/v1/tenants signed for chug.chug.gy too", (f"the console's POST of {TENANTS} with a session reaches the service as", f"the CLI's POST of {TENANTS} is 200"),
     on_tenants(retext("mutators", f'"{IDENTITY_PRODUCT}"', f'"{IDENTITY_PRODUCT}","{PRODUCT}"'))),
    ("PUT, PATCH and DELETE of /v1/tenants answered", [f"the console's {m} of {TENANTS} carrying a session is 200" for m in ("PUT", "PATCH", "DELETE")],
     on_tenants(lambda x: x["match"]["methods"].extend(["PUT", "PATCH", "DELETE"]))),
    ("what is below a tenant's end let through", f"POST {END}/now with a session is 200",
     on_end(retext("match", "/end", "/end<(/.*)?>"))),
    ("a tenant's end asked of the product identity.chug.gy",
     (f"the console's POST of {END} with a session is 403", f"POST {END} with a session from the origin {IDENTITY_PRODUCT} is 200"),
     on_end(retext("authorizer", PRODUCT, IDENTITY_PRODUCT))),
    ("a tenant's end not telling of a cookie", [f"POST {END} with a session from the origin {o} is 200" for o in OTHER_ORIGINS],
     on_end(retext("authorizer", '{{ ne (.MatchContext.Header.Get "Cookie") "" }}', "false"))),
    ("a tenant's end signed for chug.chug.gy too", (f"the console's POST of {END} with a session reaches the service as", f"the CLI's POST of {END} is 200"),
     on_end(retext("mutators", f'"{IDENTITY_PRODUCT}"', f'"{IDENTITY_PRODUCT}","{PRODUCT}"'))),
    ("GET of a tenant's end answered", f"the console's GET of {END} carrying a session is 200",
     on_end(lambda x: x["match"]["methods"].append("GET"))),
    ("an acceptance not telling of a cookie", [f"POST {ACCEPT} with a session from the origin {o} is 200" for o in OTHER_ORIGINS],
     on_rule(ACCEPT_RULE, retext("authorizer", '{{ ne (.MatchContext.Header.Get "Cookie") "" }}', "false"))),
    ("an acceptance signed no addresses", f"the console's POST of {ACCEPT} with a session tells the service its addresses are None",
     on_rule(ACCEPT_RULE, retext("mutators", ADDRESSES, ""))),
]
service_port = free_port()
service_server = ThreadingHTTPServer(("127.0.0.1", service_port), Service)
threading.Thread(target=service_server.serve_forever, daemon=True).start()
try:
    behind = Door(CONFIG, RULES_LIST, "behind-traefik")
except Refused as error:
    failures.append(str(error))
else:
    failures += [f"identity.chug.gy, in Traefik: {f}" for f in check_front(VIEW, behind.api, service_port, "traefik")]
    failures += [f"an invitation's link, in Traefik: {f}" for f in check_link(VIEW, behind.api, service_port, "link")]
    for breakage, wanted, change in LINK_BREAKAGES:
        found = check_link(View(broken(RENDER, change)), behind.api, service_port, "link-" + re.sub(r"[^a-z]+", "-", breakage.lower()))
        if unseen(wanted, found):
            failures.append(f"an invitation's link, in Traefik: the broken copy `{breakage}` is not refused for {unseen(wanted, found)}: {found[:3]}")
    for breakage, wanted, change in FRONT_BREAKAGES:
        found = check_front(View(broken(RENDER, change)), behind.api, service_port, "traefik-" + re.sub(r"[^a-z]+", "-", breakage.lower()))
        if unseen(wanted, found):
            failures.append(f"identity.chug.gy, in Traefik: the broken copy `{breakage}` is not refused for {unseen(wanted, found)}: {found[:3]}")
    behind.close()
    for breakage, wanted, change in FRONT_RULE_BREAKAGES:
        label = "behind-traefik-" + re.sub(r"[^a-z]+", "-", breakage.lower())
        try:
            behind = Door(CONFIG, with_rules(change), label)
            found = check_front(VIEW, behind.api, service_port, f"{label}-front")
            behind.close()
        except Refused as error:
            found = [str(error)]
        if unseen(wanted, found):
            failures.append(f"identity.chug.gy, in Traefik: the broken copy `{breakage}` is not refused for {unseen(wanted, found)}: {found[:3]}")
service_server.shutdown()
stand_in_server.shutdown()

if failures:
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
print(
    f"AKS door: {len(shown)} broken copies of {len({id(c) for _, c, _, _ in shown})} checks refused; "
    f"the rules run in Oathkeeper, {len(RUN_BREAKAGES) + len(IDENTITY_RUN_BREAKAGES)} broken copies refused; "
    f"identity.chug.gy's Middlewares run in Traefik {RUN_HERE}, {len(FRONT_BREAKAGES) + len(FRONT_RULE_BREAKAGES)} broken copies refused; "
    f"chug.chug.gy's for an invitation's link, {len(LINK_BREAKAGES)} refused; the template and the Job's script run; held"
)
