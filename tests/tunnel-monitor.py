#!/usr/bin/env python3
"""Refuse an AKS render in which Prometheus does not scrape cloudflared, or in
which anything else reaches it, read off `kubectl kustomize` output of every
layer cluster/aks/flux/ declares and never off the files.

    tunnel-monitor.py <repository root>

THE SERVICE IS cloudflared's. `cloudflared-metrics` in `cloudflared` selects
exactly the labels of the Deployment's pods, and has one port, `metrics`, 2000,
whose target is the container's port 2000. A selector that names other labels
reads correctly and has no endpoints.

PROMETHEUS ALONE REACHES IT, ON 2000. Some NetworkPolicy isolates every
cloudflared pod for ingress, and every rule of every policy selecting one
admits pods labelled `app.kubernetes.io/name: prometheus` in `monitoring`, by
TCP 2000, and nothing else: a rule without `from` admits every source, one
without `ports` every port. One rule does admit them, or the scrape is dropped.

THE ServiceMonitor SCRAPES THAT SERVICE AND NO OTHER. `cloudflared` in
`monitoring` carries `release: kube-prometheus-stack`, which the chart's
Prometheus selects by, names `cloudflared` alone in its namespaceSelector,
selects the Service and no other Service there, and scrapes `metrics` at
/metrics every 30s with a 10s timeout.

IN ITS OWN LAYER, `tunnel-monitor`, and neither `tunnel` nor `monitoring`
renders an object of `monitoring.coreos.com`. kustomize-controller dry-runs a
layer whole before it applies any of it, and those kinds are the `monitoring`
chart's: in `monitoring` the chart that installs them is never applied, and in
`tunnel` the cluster's only way in waits on it. `tunnel-monitor` reads
`fabric` at ./cluster/aks/tunnel-monitor, prunes, waits, and depends on
nothing, so it is applied again until the chart has installed the kind.

Each refusal is tried: after the render passes, each of MUTATIONS is made to a
copy of it and has to be refused for its reason.

WHAT THIS CANNOT SEE: that cloudflared serves on 2000 what the README says it
does, and that the chart's Prometheus carries the label the policy admits,
which only the running cluster shows.
"""

import copy
import importlib.util
import sys
from pathlib import Path

NAMESPACE = "cloudflared"
DEPLOYMENT = "cloudflared"
SERVICE = "cloudflared-metrics"
MONITOR = "cloudflared"
PORT = 2000
PORT_NAME = "metrics"
LAYER = "tunnel-monitor"
GROUP = "monitoring.coreos.com"
PROMETHEUS = {
    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "monitoring"}},
    "podSelector": {"matchLabels": {"app.kubernetes.io/name": "prometheus"}},
}
FABRIC = {"kind": "GitRepository", "name": "fabric"}


def matches(selector, labels):
    """Whether a label selector selects LABELS; None for one this cannot read."""
    labels = labels or {}
    if any(labels.get(k) != v for k, v in (selector.get("matchLabels") or {}).items()):
        return False
    for expression in selector.get("matchExpressions") or []:
        key, operator, values = expression.get("key"), expression.get("operator"), expression.get("values") or []
        if operator == "In" and labels.get(key) not in values:
            return False
        if operator == "NotIn" and key in labels and labels[key] in values:
            return False
        if operator == "Exists" and key not in labels:
            return False
        if operator == "DoesNotExist" and key in labels:
            return False
        if operator not in ("In", "NotIn", "Exists", "DoesNotExist"):
            return None
    return True


def found(rendered, kind, namespace, name):
    return [
        d
        for documents in rendered.values()
        for d in documents
        if d.get("kind") == kind
        and (d.get("metadata") or {}).get("namespace") == namespace
        and (d.get("metadata") or {}).get("name") == name
    ]


def refusals(layers, rendered):
    """What is wrong with the scrape, given LAYERS, the Flux Kustomizations by
    name, and RENDERED, each layer's documents by name."""
    out = []

    deployments = found(rendered, "Deployment", NAMESPACE, DEPLOYMENT)
    if len(deployments) != 1:
        return [f"the layers render {len(deployments)} Deployments {NAMESPACE}/{DEPLOYMENT}, not one"]
    template = deployments[0]["spec"]["template"]
    pod_labels = (template.get("metadata") or {}).get("labels") or {}
    container_ports = {
        p.get("name"): p.get("containerPort")
        for c in template["spec"].get("containers") or []
        for p in c.get("ports") or []
    }

    # --- the Service
    services = found(rendered, "Service", NAMESPACE, SERVICE)
    service_labels = None
    if len(services) != 1:
        out.append(f"the layers render {len(services)} Services {NAMESPACE}/{SERVICE}, not one: nothing gives Prometheus cloudflared's metrics")
    else:
        spec = services[0].get("spec") or {}
        service_labels = (services[0].get("metadata") or {}).get("labels") or {}
        if spec.get("selector") != pod_labels:
            out.append(f"Service {SERVICE} selects {spec.get('selector')}, not cloudflared's pods' labels {pod_labels}")
        ports = spec.get("ports") or []
        target = ports[0].get("targetPort") if len(ports) == 1 else None
        target = container_ports.get(target) if isinstance(target, str) else target
        if (
            len(ports) != 1
            or ports[0].get("name") != PORT_NAME
            or ports[0].get("port") != PORT
            or ports[0].get("protocol", "TCP") != "TCP"
            or target != PORT
        ):
            out.append(f"Service {SERVICE} does not have one port, `{PORT_NAME}`, {PORT} to cloudflared's {PORT}: {ports}")

    # --- who reaches cloudflared
    isolated, admitted = False, False
    for policy in (
        d for documents in rendered.values() for d in documents
        if d.get("kind") == "NetworkPolicy" and (d.get("metadata") or {}).get("namespace") == NAMESPACE
    ):
        spec = policy.get("spec") or {}
        policy_name = policy["metadata"].get("name")
        selects = matches(spec.get("podSelector") or {}, pod_labels)
        if selects is None:
            out.append(f"NetworkPolicy {policy_name} selects pods by an expression this cannot read")
            continue
        types = spec.get("policyTypes") or (["Ingress"] + (["Egress"] if "egress" in spec else []))
        if not selects or "Ingress" not in types:
            continue
        isolated = True
        for rule in spec.get("ingress") or []:
            sources = rule.get("from")
            ports = [{"protocol": p.get("protocol", "TCP"), "port": p.get("port"), **({"endPort": p["endPort"]} if "endPort" in p else {})} for p in rule.get("ports") or []]
            if not sources:
                out.append(f"NetworkPolicy {policy_name} admits every source to cloudflared: a rule without `from`")
            elif any(source != PROMETHEUS for source in sources):
                out.append(f"NetworkPolicy {policy_name} admits {sources} to cloudflared, not Prometheus in `monitoring` alone")
            if ports != [{"protocol": "TCP", "port": PORT}]:
                out.append(f"NetworkPolicy {policy_name} admits cloudflared's {ports or 'every port'}, not TCP {PORT} alone")
            if sources and all(source == PROMETHEUS for source in sources) and ports == [{"protocol": "TCP", "port": PORT}]:
                admitted = True
    if not isolated:
        out.append("no NetworkPolicy isolates cloudflared's pods for ingress: anything reaches them")
    elif not admitted:
        out.append(f"no NetworkPolicy admits Prometheus to cloudflared on {PORT}: the scrape is dropped")

    # --- the ServiceMonitor, and its layer
    where = [
        (layer, d) for layer, documents in rendered.items() for d in documents
        if d.get("kind") == "ServiceMonitor" and (d.get("metadata") or {}).get("name") == MONITOR
        and (d.get("metadata") or {}).get("namespace") == "monitoring"
    ]
    if len(where) != 1:
        out.append(f"the layers render {len(where)} ServiceMonitors monitoring/{MONITOR}, not one: nothing scrapes cloudflared")
    else:
        layer, monitor = where[0]
        spec = monitor.get("spec") or {}
        if layer != LAYER:
            out.append(f"ServiceMonitor {MONITOR} is in the layer `{layer}`, not `{LAYER}`")
        if ((monitor["metadata"].get("labels") or {}).get("release")) != "kube-prometheus-stack":
            out.append(f"ServiceMonitor {MONITOR} lacks `release: kube-prometheus-stack`, so the chart's Prometheus does not read it")
        if spec.get("namespaceSelector") != {"matchNames": [NAMESPACE]}:
            out.append(f"ServiceMonitor {MONITOR} selects the namespaces {spec.get('namespaceSelector')}, not `{NAMESPACE}` alone")
        selector = spec.get("selector") or {}
        others = [
            d["metadata"].get("name")
            for documents in rendered.values() for d in documents
            if d.get("kind") == "Service" and d["metadata"].get("namespace") == NAMESPACE
            and d["metadata"].get("name") != SERVICE and matches(selector, d["metadata"].get("labels")) is not False
        ]
        if service_labels is not None and matches(selector, service_labels) is not True:
            out.append(f"ServiceMonitor {MONITOR} does not select Service {SERVICE}")
        if others:
            out.append(f"ServiceMonitor {MONITOR} selects other Services in `{NAMESPACE}`: {others}")
        endpoints = spec.get("endpoints") or []
        if [(e.get("port"), e.get("path"), e.get("interval"), e.get("scrapeTimeout")) for e in endpoints] != [
            (PORT_NAME, "/metrics", "30s", "10s")
        ]:
            out.append(f"ServiceMonitor {MONITOR} does not scrape port `{PORT_NAME}` at /metrics every 30s within 10s: {endpoints}")

    for layer in ("tunnel", "monitoring"):
        for d in rendered.get(layer, []):
            if str(d.get("apiVersion", "")).split("/")[0] == GROUP:
                out.append(
                    f"the layer `{layer}` renders {d.get('kind')} {d['metadata'].get('name')} of {GROUP}, "
                    "a kind the `monitoring` chart installs, so its dry run fails without it"
                )

    spec = (layers.get(LAYER) or {}).get("spec")
    if spec is None:
        out.append(f"cluster/aks/flux declares no layer `{LAYER}`")
    else:
        if (spec.get("sourceRef"), spec.get("path"), spec.get("prune"), spec.get("wait")) != (
            FABRIC, f"./cluster/aks/{LAYER}", True, True
        ):
            out.append(f"the layer `{LAYER}` does not apply ./cluster/aks/{LAYER} from `fabric`, pruning and waiting")
        if spec.get("dependsOn"):
            out.append(f"the layer `{LAYER}` depends on {spec['dependsOn']}: it is applied again until the kind is installed, and waits on nothing")
    return out


# --- each refusal, tried ------------------------------------------------------


def _one(rendered, kind, namespace, name):
    return found(rendered, kind, namespace, name)[0]


def _drop(rendered, kind, namespace, name):
    for layer, documents in rendered.items():
        rendered[layer] = [d for d in documents if d not in found({layer: documents}, kind, namespace, name)]


def _policy(rendered):
    return _one(rendered, "NetworkPolicy", NAMESPACE, "cloudflared-admits-prometheus")


def _monitor(rendered):
    return _one(rendered, "ServiceMonitor", "monitoring", MONITOR)


def _move_monitor(rendered, to):
    monitor = _monitor(rendered)
    _drop(rendered, "ServiceMonitor", "monitoring", MONITOR)
    rendered.setdefault(to, []).append(monitor)


MUTATIONS = [
    ("the Service removed", "Services cloudflared/cloudflared-metrics",
     lambda l, r: _drop(r, "Service", NAMESPACE, SERVICE)),
    ("the Service selecting other labels", "not cloudflared's pods' labels",
     lambda l, r: _one(r, "Service", NAMESPACE, SERVICE)["spec"].update(selector={"app": "traefik"})),
    ("the Service on 2001", "does not have one port",
     lambda l, r: _one(r, "Service", NAMESPACE, SERVICE)["spec"]["ports"][0].update(port=2001)),
    ("the Service's port named otherwise", "does not have one port",
     lambda l, r: _one(r, "Service", NAMESPACE, SERVICE)["spec"]["ports"][0].update(name="http")),
    ("the Service given a second port", "does not have one port",
     lambda l, r: _one(r, "Service", NAMESPACE, SERVICE)["spec"]["ports"].append({"name": "other", "port": 2001})),
    ("the policy admitting another namespace", "not Prometheus in `monitoring` alone",
     lambda l, r: _policy(r)["spec"]["ingress"][0]["from"][0]["namespaceSelector"].update(
         matchLabels={"kubernetes.io/metadata.name": "chuggy"})),
    ("the policy admitting another pod in monitoring", "not Prometheus in `monitoring` alone",
     lambda l, r: _policy(r)["spec"]["ingress"][0]["from"].append(
         {**PROMETHEUS, "podSelector": {"matchLabels": {"app.kubernetes.io/name": "grafana"}}})),
    ("the policy admitting another port", "not TCP 2000 alone",
     lambda l, r: _policy(r)["spec"]["ingress"][0]["ports"].append({"protocol": "TCP", "port": 2001})),
    ("the policy admitting every port", "every port",
     lambda l, r: _policy(r)["spec"]["ingress"][0].pop("ports")),
    ("the policy with no `from`", "a rule without `from`",
     lambda l, r: _policy(r)["spec"]["ingress"][0].pop("from")),
    ("the policy admitting nothing", "the scrape is dropped",
     lambda l, r: _policy(r)["spec"].pop("ingress")),
    ("no policy", "anything reaches them",
     lambda l, r: _drop(r, "NetworkPolicy", NAMESPACE, "cloudflared-admits-prometheus")),
    ("a second policy admitting everything", "a rule without `from`",
     lambda l, r: r["tunnel"].append({
         "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
         "metadata": {"name": "open", "namespace": NAMESPACE},
         "spec": {"podSelector": {}, "policyTypes": ["Ingress"], "ingress": [{}]}})),
    ("the ServiceMonitor removed", "nothing scrapes cloudflared",
     lambda l, r: _drop(r, "ServiceMonitor", "monitoring", MONITOR)),
    ("the ServiceMonitor without its release label", "lacks `release: kube-prometheus-stack`",
     lambda l, r: _monitor(r)["metadata"].pop("labels")),
    ("the ServiceMonitor selecting another namespace", "not `cloudflared` alone",
     lambda l, r: _monitor(r)["spec"].update(namespaceSelector={"matchNames": ["kube-system"]})),
    ("the ServiceMonitor selecting every namespace", "not `cloudflared` alone",
     lambda l, r: _monitor(r)["spec"].update(namespaceSelector={"any": True})),
    ("the ServiceMonitor selecting another Service", "does not select Service cloudflared-metrics",
     lambda l, r: _monitor(r)["spec"].update(selector={"matchLabels": {"app": "traefik"}})),
    ("the ServiceMonitor naming another port", "does not scrape port `metrics`",
     lambda l, r: _monitor(r)["spec"]["endpoints"][0].update(port="http")),
    ("the ServiceMonitor in `tunnel`", "the layer `tunnel` renders ServiceMonitor",
     lambda l, r: _move_monitor(r, "tunnel")),
    ("the ServiceMonitor in `monitoring`", "the layer `monitoring` renders ServiceMonitor",
     lambda l, r: _move_monitor(r, "monitoring")),
    ("`tunnel-monitor` waiting on `monitoring`", "depends on",
     lambda l, r: l[LAYER]["spec"].update(dependsOn=[{"name": "monitoring"}])),
    ("`tunnel-monitor` undeclared", "declares no layer `tunnel-monitor`",
     lambda l, r: l.pop(LAYER)),
]


def tried(layers, rendered):
    """Each mutation that is not refused for its reason, by what it is."""
    missed = []
    for what, reason, mutate in MUTATIONS:
        l, r = copy.deepcopy(layers), copy.deepcopy(rendered)
        mutate(l, r)
        if not any(reason in refusal for refusal in refusals(l, r)):
            missed.append(f"{what} is not refused for `{reason}`: {refusals(l, r)}")
    return missed


def main(root):
    spec = importlib.util.spec_from_file_location("aks_release_layer", root / "tests" / "aks-release-layer.py")
    release_layer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(release_layer)
    flux = release_layer.kustomize(root / "cluster" / "aks" / "flux")
    layers = {d["metadata"]["name"]: d for d in flux if d.get("kind") == "Kustomization"}
    rendered = {}
    for name, layer in layers.items():
        try:
            rendered[name] = [d for d in release_layer.render(root, layer) if d]
        except release_layer.Unrenderable as error:
            raise SystemExit(f"tunnel-monitor: {error}")
    failures = refusals(layers, rendered)
    if not failures:
        failures = tried(layers, rendered)
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve()))
