#!/usr/bin/env python3
"""Refuse an orchestrator whose build or deploy can fail with nobody told, or
that says one failed when it is only being tried again.

    aks-chug-alerts.py <repository root> <work directory>

THE RULES ARE EVALUATED, NOT READ. promtool runs both over the series
kube-state-metrics makes, a sample a minute, and each case below is one story
of a build or a deploy and what is firing at the minutes named.

THE SERIES ARE ONES kube-state-metrics IS TOLD TO MAKE. Each metric and label
the rules select by is in its configuration, as the `monitoring` layer renders
it, and it may list and watch the kind: a name in one and not the other is a
rule that never fires. The kinds gtr's release reads are all still there.

EVERY ALERT REACHES THE RECEIVER, AND NO OTHER ALERT DOES. The operator adds
`namespace=<the AlertmanagerConfig's>` to the route, so each rule's own labels
are matched against that and the route's matchers. The operator's settings
still read that namespace.

THE MESSAGES ARE RENDERED by amtool, for an alert that starts and one that
ends, from the annotations promtool holds the rules to.

THE ADDRESS IS A SECRET'S KEY AND WRITTEN NOWHERE. The receiver names the
Secret the `secrets` layer writes from the vault; no file here holds a
webhook's address; and infra/azure/chug.tf declares the vault secret, leaves
it out of what the server reads, and grants it to External Secrets.

WHAT THIS CANNOT SEE: that kube-state-metrics reads a TaskRun as its
configuration says, that the address is a webhook's, and that Discord answers.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1]).resolve()
WORK = Path(sys.argv[2]).resolve()
AKS = ROOT / "cluster" / "aks"
NAMESPACE = "monitoring"
VAULT_SECRET = "chug-alert-discord"
BUILD, DEPLOY = "ChugBuildFailed", "ChugDeployFailed"
MINUTES = 40
# What minute 0 is in a completion time, which is compared only with another.
EPOCH = 1_800_000_000

failures = []


def refuse(message):
    failures.append(message)


def kustomize(name):
    ran = subprocess.run(
        ["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(AKS / name)],
        capture_output=True,
        text=True,
    )
    if ran.returncode != 0:
        raise SystemExit(f"cluster/aks/{name} does not render: {ran.stderr.strip()}")
    return [document for document in yaml.safe_load_all(ran.stdout) if document]


def one(documents, kind, name):
    found = [d for d in documents if d["kind"] == kind and d["metadata"]["name"] == name]
    if len(found) != 1:
        raise SystemExit(f"expected one {kind} {name}, found {len(found)}")
    return found[0]


alerts_layer = kustomize("chug-alerts")
rule = one(alerts_layer, "PrometheusRule", "chug")
config = one(alerts_layer, "AlertmanagerConfig", "chug")
values = one(kustomize("monitoring"), "HelmRelease", "kube-prometheus-stack")["spec"]["values"]
if len(alerts_layer) != 2:
    refuse(f"the layer applies {sorted(d['kind'] for d in alerts_layer)}, not one rule and one receiver")
layer = one(kustomize("flux"), "Kustomization", "chug-alerts")
if {"name": "monitoring"} not in (layer["spec"].get("dependsOn") or []):
    refuse("the layer does not wait on `monitoring`, whose release installs its kinds")

# --- the rules, evaluated ----------------------------------------------------

if rule["metadata"]["namespace"] != NAMESPACE or rule["metadata"]["labels"].get("release") != "kube-prometheus-stack":
    refuse("this Prometheus does not select the PrometheusRule: it lacks release=kube-prometheus-stack")
rules = {entry["alert"]: entry for group in rule["spec"]["groups"] for entry in group["rules"]}
if set(rules) != {BUILD, DEPLOY}:
    raise SystemExit(f"the rules are {sorted(rules)}, not {BUILD} and {DEPLOY}")
(WORK / "rules.yaml").write_text(yaml.safe_dump(rule["spec"]))


def series(metric, labels, minutes):
    """A series with a sample at each minute the function gives a value, and
    gone at the others, as a scrape without it says it is."""
    selector = ",".join(f'{key}="{value}"' for key, value in labels.items())
    samples = (minutes(minute) for minute in range(MINUTES + 1))
    return {
        "series": f"{metric}{{{selector}}}",
        "values": " ".join("stale" if sample is None else str(sample) for sample in samples),
    }


def run(name, succeeded, ended, until=MINUTES, namespace="chug-build"):
    """A TaskRun that ended at a minute, there until it is deleted."""
    labels = {"exported_namespace": namespace, "name": name, "succeeded": succeeded, "namespace": NAMESPACE}
    return series(
        "tekton_taskrun_completion_time",
        labels,
        lambda minute: EPOCH + ended * 60 if max(ended, 0) <= minute <= until else None,
    )


def kustomization(name, spans, revision="1.0.0", namespace="flux-system", **labels):
    """A Kustomization's series, one for each readiness it goes through."""
    return [
        series(
            "gotk_resource_info",
            {
                "customresource_kind": "Kustomization",
                "exported_namespace": namespace,
                "name": name,
                "namespace": NAMESPACE,
                "ready": ready,
                "revision": revision,
                **labels,
            },
            lambda minute, ready=ready: 1 if any(r == ready and a <= minute < b for r, a, b in spans) else None,
        )
        for ready in sorted({r for r, _, _ in spans})
    ]


ALWAYS = MINUTES + 1
FLAPPING = [("True", 0, 5)] + [("Unknown" if m % 2 else "False", m, m + 1) for m in range(5, 25)] + [("True", 25, ALWAYS)]
GOOD = run("good", "True", -60)
FIRES, SILENT = ((),), ()

# name: (series, the alert, {minute: the `name` of each one firing, or an
# empty tuple for one without}).
CASES = {
    "builds-succeed": ([GOOD, run("next", "True", 10)], BUILD, {0: SILENT, 10: SILENT, 30: SILENT}),
    "a-build-fails": ([GOOD, run("bad", "False", 10)], BUILD, {9: SILENT, 10: FIRES, 40: FIRES}),
    # The retry runs from 15 to 20, with no series until it ends.
    "a-build-fails-and-its-retry-succeeds": (
        [GOOD, run("bad", "False", 10), run("retry", "True", 20)],
        BUILD,
        {10: FIRES, 16: FIRES, 19: FIRES, 20: SILENT, 40: SILENT},
    ),
    "every-retry-fails": (
        [GOOD, run("bad", "False", 10), run("again", "False", 20), run("and-again", "False", 30)],
        BUILD,
        {minute: FIRES for minute in range(10, 41, 5)},
    ),
    "the-last-success-is-deleted-by-the-tenth-failure": (
        [run("good", "True", -60, until=20), run("bad", "False", 10)],
        BUILD,
        {20: FIRES, 21: FIRES, 40: FIRES},
    ),
    "the-first-build-of-all-fails": ([run("bad", "False", 10)], BUILD, {9: SILENT, 10: FIRES}),
    "an-old-failure-before-a-success": ([run("bad", "False", -90), GOOD], BUILD, {0: SILENT, 40: SILENT}),
    "another-build-system's-run-fails": (
        [GOOD, run("bad", "False", 10, namespace="chuggy-build")],
        BUILD,
        {10: SILENT, 40: SILENT},
    ),
    "nothing-is-built": ([], BUILD, {0: SILENT, 40: SILENT}),
    "a-deploy-goes-well": (
        [
            *kustomization("chug-migrate", [("True", 0, 5), ("Unknown", 5, 6), ("True", 6, ALWAYS)]),
            *kustomization("chug-effects", [("True", 0, 5), ("False", 5, 7), ("True", 7, ALWAYS)]),
            *kustomization("chug-api", [("True", 0, 5), ("False", 5, 8), ("True", 8, ALWAYS)]),
        ],
        DEPLOY,
        {minute: SILENT for minute in range(0, 41, 4)},
    ),
    "the-effects-fail-and-the-api-waits": (
        [
            *kustomization("chug-migrate", [("True", 0, ALWAYS)]),
            *kustomization("chug-effects", FLAPPING),
            *kustomization("chug-api", [("True", 0, 5), ("False", 5, 26), ("True", 26, ALWAYS)]),
        ],
        DEPLOY,
        {14: SILENT, 15: ("chug-api", "chug-effects"), 24: ("chug-api", "chug-effects"), 25: ("chug-api",), 26: SILENT},
    ),
    "a-new-release-fails-as-the-last-did": (
        kustomization("chug-migrate", [("False", 0, 7)])
        + kustomization("chug-migrate", [("False", 7, ALWAYS)], revision="2.0.0"),
        DEPLOY,
        {9: SILENT, 10: ("chug-migrate",), 30: ("chug-migrate",)},
    ),
    "a-person-suspended-it": (
        kustomization("chug-api", [("False", 0, ALWAYS)], suspended="true"),
        DEPLOY,
        {10: SILENT, 40: SILENT},
    ),
    "another-layer-fails": (
        kustomization("chuggy", [("False", 0, ALWAYS)]) + kustomization("chug-gy", [("False", 0, ALWAYS)]),
        DEPLOY,
        {10: SILENT, 40: SILENT},
    ),
}


def annotations(alert, name):
    return {key: text.replace("{{ $labels.name }}", name) for key, text in rules[alert]["annotations"].items()}


def promtool(*arguments):
    return subprocess.run(["promtool", *arguments], cwd=WORK, capture_output=True, text=True)


checked = promtool("check", "rules", "rules.yaml")
if checked.returncode != 0:
    raise SystemExit(f"promtool does not take the rules: {checked.stderr or checked.stdout}")
for case, (given, alert, expected) in CASES.items():
    tests = [
        {
            "interval": "1m",
            "input_series": given,
            "alert_rule_test": [
                {
                    "eval_time": f"{minute}m",
                    "alertname": alert,
                    "exp_alerts": [
                        {
                            "exp_labels": {**rules[alert]["labels"], **({"name": name} if name else {})},
                            "exp_annotations": annotations(alert, name or ""),
                        }
                        for name in names
                    ],
                }
                for minute, names in expected.items()
            ],
        }
    ]
    (WORK / "case.yaml").write_text(
        yaml.safe_dump({"rule_files": ["rules.yaml"], "evaluation_interval": "1m", "tests": tests})
    )
    ran = promtool("test", "rules", "case.yaml")
    if ran.returncode != 0:
        refuse(f"{case}: {alert} is not as expected:\n{ran.stdout}{ran.stderr}")

# --- the series they read ----------------------------------------------------

state = values["kube-state-metrics"]
listed = {
    (group, resource)
    for entry in state["rbac"]["extraRules"]
    if {"list", "watch"} <= set(entry["verbs"])
    for group in entry["apiGroups"]
    for resource in entry["resources"]
}
made = {}
for resource in state["customResourceState"]["config"]["spec"]["resources"]:
    gvk = resource["groupVersionKind"]
    kind = gvk["kind"]
    plural = f"{kind.lower()[:-1]}ies" if kind.endswith("y") else f"{kind.lower()}s"
    if (gvk["group"], plural) not in listed:
        refuse(f"kube-state-metrics reads {kind} and may not list and watch {plural}")
    for metric in resource["metrics"]:
        labels = set(metric["labelsFromPath"])
        labels |= set(((metric["each"].get("info") or {}).get("labelsFromPath")) or {})
        made[(f"{resource['metricNamePrefix']}_{metric['name']}", kind)] = (metric, labels | {"customresource_kind"})
gtr = one(kustomize("../apps"), "HelmRelease", "kube-prometheus-stack")["spec"]["values"]["kube-state-metrics"]
for section in (("rbac", "extraRules"), ("customResourceState", "config", "spec", "resources")):
    theirs, ours = gtr, state
    for key in section:
        theirs, ours = theirs[key], ours[key]
    if ours[: len(theirs)] != theirs:
        refuse(f"kube-state-metrics' {'.'.join(section)} is not gtr's with entries added after it")
for alert, kind in ((BUILD, "TaskRun"), (DEPLOY, "Kustomization")):
    for metric, selector in re.findall(r"(\w+)\{([^}]*)\}", rules[alert]["expr"]):
        if (metric, kind) not in made:
            refuse(f"{alert} reads {metric}, which kube-state-metrics is not told to make of a {kind}")
            continue
        for label in re.findall(r"(\w+)\s*(?:=~|!~|!=|=)", selector):
            if label not in made[(metric, kind)][1]:
                refuse(f"{alert} selects by {label}, which {metric} does not carry")
metric, _ = made.get(("tekton_taskrun_completion_time", "TaskRun"), ({}, None))
if metric and (
    metric["each"] != {"type": "Gauge", "gauge": {"path": ["status", "completionTime"]}}
    or metric["labelsFromPath"]["succeeded"] != ["status", "conditions", "[type=Succeeded]", "status"]
):
    refuse("tekton_taskrun_completion_time is not when a run ended, by its Succeeded condition")

# --- the route ---------------------------------------------------------------

route, receivers = config["spec"]["route"], config["spec"]["receivers"]
if config["metadata"]["namespace"] != NAMESPACE:
    refuse(f"the AlertmanagerConfig is in {config['metadata']['namespace']}, where the operator reads none")
if NAMESPACE not in values["prometheusOperator"]["alertmanagerConfigNamespaces"]:
    refuse("the Prometheus operator does not read an AlertmanagerConfig in monitoring")
spec = values["alertmanager"].get("alertmanagerSpec") or {}
for setting in ("alertmanagerConfigMatcherStrategy", "alertmanagerConfigSelector", "alertmanagerConfigNamespaceSelector"):
    if spec.get(setting):
        refuse(f"Alertmanager sets {setting}, and the route here is matched as if it did not")
if route.get("matchers") != [{"name": "app", "value": "chug"}] or route.get("routes"):
    refuse(f"the route matches {route.get('matchers')}, not app=chug alone")
for alert, entry in rules.items():
    if (entry["labels"].get("app"), entry["labels"].get("namespace")) != ("chug", NAMESPACE):
        refuse(f"{alert} carries {entry['labels']}, which the route and its namespace do not match")
if route.get("groupBy") != ["alertname"]:
    refuse("the route does not group by alert, so a deploy's layers are a message each")
if len(receivers) != 1 or receivers[0]["name"] != route["receiver"] or set(receivers[0]) != {"name", "discordConfigs"}:
    raise SystemExit("the route's receiver is not the one receiver, Discord")
(discord,) = receivers[0]["discordConfigs"]

# --- the messages ------------------------------------------------------------


def message(status, alert, names):
    """The title and the text Alertmanager sends of a group of one alert."""
    made_of = [
        {
            "status": status,
            "labels": {**rules[alert]["labels"], "alertname": alert, **({"name": name} if name else {})},
            "annotations": annotations(alert, name or ""),
            "startsAt": "2026-12-23T00:00:00Z",
            "endsAt": "2026-12-23T00:20:00Z",
        }
        for name in names
    ]
    shared = {k: v for k, v in made_of[0]["annotations"].items() if all(m["annotations"][k] == v for m in made_of)}
    data = {
        "receiver": "discord",
        "status": status,
        "alerts": made_of,
        "groupLabels": {"alertname": alert},
        "commonLabels": rules[alert]["labels"],
        "commonAnnotations": shared,
        "externalURL": "",
    }
    (WORK / "data.json").write_text(json.dumps(data))
    (WORK / "none.tmpl").write_text("")
    rendered = []
    for text in (discord["title"], discord["message"]):
        ran = subprocess.run(
            [
                "amtool", "template", "render",
                f"--template.glob={WORK}/none.tmpl",
                f"--template.data={WORK}/data.json",
                f"--template.text={text}",
            ],
            capture_output=True,
            text=True,
        )
        if ran.returncode != 0:
            raise SystemExit(f"amtool does not render `{text}`: {ran.stderr}")
        rendered.append(ran.stdout.strip())
    return tuple(rendered)


MESSAGES = {
    ("firing", BUILD, (None,)): (
        "The newest build of the orchestrator failed",
        "Nothing newer than the last good build is deployed. It is tried again every five minutes until it "
        "succeeds. `kubectl -n chug-build get taskruns` lists the builds.",
    ),
    ("resolved", BUILD, (None,)): (
        "Over: The newest build of the orchestrator failed",
        "A newer build succeeded.",
    ),
    ("firing", DEPLOY, ("chug-effects", "chug-api")): (
        "A deploy of the orchestrator failed",
        "`chug-effects` has not been ready for ten minutes. "
        "`kubectl -n flux-system get kustomization chug-effects` says why.\n"
        "`chug-api` has not been ready for ten minutes. "
        "`kubectl -n flux-system get kustomization chug-api` says why.",
    ),
    ("resolved", DEPLOY, ("chug-effects", "chug-api")): (
        "Over: A deploy of the orchestrator failed",
        "`chug-effects` is ready again.\n`chug-api` is ready again.",
    ),
}
if discord.get("sendResolved") is not True:
    refuse("nothing is said when an alert ends")
for (status, alert, names), expected in MESSAGES.items():
    said = message(status, alert, names)
    if said != expected:
        refuse(f"{alert}, {status}, says {said}, not {expected}")

# --- the address -------------------------------------------------------------

if discord.get("apiURL") != {"name": "chug-alert", "key": "discord"}:
    refuse(f"the receiver's address is {discord.get('apiURL')}, not chug-alert's `discord`")
mapped = one(kustomize("secrets"), "ClusterExternalSecret", "chug-alert")["spec"]
if mapped["namespaceSelectors"] != [{"matchLabels": {"kubernetes.io/metadata.name": NAMESPACE}}]:
    refuse("chug-alert is written beyond monitoring")
if mapped["externalSecretSpec"]["data"] != [{"secretKey": "discord", "remoteRef": {"key": VAULT_SECRET}}]:
    refuse(f"chug-alert is not the vault's {VAULT_SECRET}")
for path in [ROOT / "README.md", *(ROOT / "cluster").rglob("*"), *(ROOT / "infra").rglob("*")]:
    if path.is_file() and re.search(rb"discord(app)?\.com/api/(v\d+/)?webhooks/\d", path.read_bytes()):
        refuse(f"{path.relative_to(ROOT)} holds a Discord webhook's address")

chug_tf = (ROOT / "infra" / "azure" / "chug.tf").read_text()
declared = re.search(r"chug_secrets = toset\(\[(.*?)\]\)", chug_tf, re.S)
left_out = re.search(r"chug_reads\s*=\s*setsubtract\(local\.chug_secrets, \[([^\]]*)\]\)", chug_tf)
if not declared or f'"{VAULT_SECRET}"' not in declared.group(1):
    refuse(f"infra/azure/chug.tf does not declare {VAULT_SECRET}")
if not left_out or f'"{VAULT_SECRET}"' not in left_out.group(1):
    refuse(f"infra/azure/chug.tf does not leave {VAULT_SECRET} out of chug_reads: the server's identity would read it")
grants = re.findall(r'resource "azurerm_role_assignment" "\w+" \{(.*?)\n\}', chug_tf, re.S)
if not any(
    f'chug_secret["{VAULT_SECRET}"].id' in grant
    and '"Key Vault Secrets User"' in grant
    and 'workload["external-secrets"].principal_id' in grant
    for grant in grants
):
    refuse(f"infra/azure/chug.tf does not let External Secrets read {VAULT_SECRET}")

for failure in failures:
    print(f"aks-chug-alerts: {failure}", file=sys.stderr)
if failures:
    sys.exit(1)
print(f"aks-chug-alerts: {len(CASES)} stories, {len(MESSAGES)} messages, held")
