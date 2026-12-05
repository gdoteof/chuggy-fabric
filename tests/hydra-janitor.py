#!/usr/bin/env python3
"""Refuse a rendered cluster in which Hydra's janitor would prune by other
lifetimes, other rows or another database than the server's, or would be handed
the server's connections.

THE LIFETIMES ARE THE SERVER'S FILE. The janitor deletes a token by its
`requested_at` against `ttl.access_token` and `ttl.refresh_token` in the file
`--config` names, and without one it decides by Hydra's defaults. So its
`--config` is held to a file of a volume that is the very ConfigMap the `hydra`
Deployment mounts, as the render names it: kustomize rewrites both to the
generated name, and a janitor naming another one reads a configuration the
server does not.

THE IMAGE IS THE SERVER'S, digest included, since the janitor's idea of the
schema is its image's.

THE DATABASE IS THE SERVER'S ROLE, `dsn` of Secret `hydra`, read through `-e`:
the janitor deletes rows and issues no DDL, which is the migrating role's.

ONLY THE TOKENS ARE PRUNED. The arguments are `janitor`, `--tokens`, `-e`,
`--config` and its file and `--limit` and a number, and nothing else: the flow
and grant cleanups are not run, and a `--keep-if-younger` or a `--…-lifespan`
flag would be a second copy of a lifetime the file already states.

THE POD REACHES POSTGRESQL AND NO SERVICE REACHES IT. It carries the label
`postgres-admits-labelled-clients` admits from `ory`, and an `ory` arm of that
policy selects it. No Service in `ory` selects it, since a Service that did
would send its clients to a pod that serves nothing.
"""

import sys
from pathlib import Path, PurePosixPath

import yaml

ORY = "ory"
CONTROL = "chuggy"
SERVER = "hydra"
JANITOR = "hydra-janitor"

DSN = ("DSN", "hydra", "dsn")
POSTGRES_POLICY = "postgres-admits-labelled-clients"
POSTGRES_CLIENT = ("chuggy.dev/postgres-client", "true")
NAMESPACE_LABEL = "kubernetes.io/metadata.name"

COMMAND = "janitor"
CONFIG = "--config"
LIMIT = "--limit"
REQUIRED = ("--tokens", "-e")
NOT_WANTED = ("--requests", "--grants", "--keep-if-younger")


def refuse(message):
    raise SystemExit(f"hydra janitor: {message}")


def objects(path):
    return [document for document in yaml.safe_load_all(Path(path).read_text()) if document]


def one(documents, kind, name, namespace):
    found = [
        document
        for document in documents
        if document.get("kind") == kind
        and document["metadata"]["name"] == name
        and document["metadata"].get("namespace") == namespace
    ]
    if len(found) != 1:
        refuse(f"expected one {kind} {namespace}/{name}, found {len(found)}")
    return found[0]


def selects(selector, labels):
    for key, value in (selector.get("matchLabels") or {}).items():
        if labels.get(key) != value:
            return False
    for expression in selector.get("matchExpressions") or []:
        if expression["operator"] != "In":
            refuse(f"a selector uses {expression['operator']!r}, which this gate cannot evaluate")
        if labels.get(expression["key"]) not in expression["values"]:
            return False
    return True


def config_map(pod, entry, path):
    """The ConfigMap whose file `path` is in this container, through its one
    mount and its one volume."""
    mounts = [
        mount
        for mount in entry.get("volumeMounts") or []
        if mount.get("mountPath") == str(path.parent)
    ]
    if len(mounts) != 1 or "subPath" in mounts[0]:
        refuse(f"the {entry['name']} container has no one whole mount at {path.parent}")
    volumes = [volume for volume in pod.get("volumes") or [] if volume["name"] == mounts[0]["name"]]
    if len(volumes) != 1 or "configMap" not in volumes[0]:
        refuse(f"the volume {mounts[0]['name']!r} of {entry['name']} is not one ConfigMap")
    return volumes[0]["configMap"]["name"]


def config_path(entry):
    args = entry.get("args") or []
    if args.count(CONFIG) != 1 or args.index(CONFIG) + 1 >= len(args):
        refuse(f"the {entry['name']} container does not name one {CONFIG} and its value")
    return PurePosixPath(args[args.index(CONFIG) + 1])


def held_arguments(entry):
    """`janitor`, then the token cleanup's flags and nothing else."""
    if "command" in entry:
        refuse("the janitor container overrides the image's command, so its args are not what runs")
    args = list(entry.get("args") or [])
    if not args or args[0] != COMMAND:
        refuse(f"the janitor container's args do not start with {COMMAND!r}: {args}")
    for flag in args[1:]:
        name = flag.split("=", 1)[0]
        if name in NOT_WANTED or (name.startswith("--") and name.endswith("-lifespan")):
            refuse(f"the janitor is given {flag!r}; it runs the token cleanup by the config file's lifetimes alone")
    rest = args[1:]
    for flag in REQUIRED:
        if rest.count(flag) != 1:
            refuse(f"the janitor's args name {flag!r} {rest.count(flag)} times, wanted once")
        rest.remove(flag)
    index = rest.index(CONFIG) if CONFIG in rest else None
    if index is None or index + 1 >= len(rest):
        refuse(f"the janitor's args name no {CONFIG} and its value")
    del rest[index : index + 2]
    limits = [flag for flag in rest if flag == LIMIT or flag.startswith(LIMIT + "=")]
    if len(limits) != 1:
        refuse(f"the janitor's args name {LIMIT} {len(limits)} times, wanted once")
    index = rest.index(limits[0])
    if limits[0] == LIMIT:
        if index + 1 >= len(rest):
            refuse(f"the janitor's {LIMIT} has no value")
        value = rest[index + 1]
        del rest[index : index + 2]
    else:
        value = limits[0].split("=", 1)[1]
        del rest[index]
    if not value.isdigit() or int(value) <= 0:
        refuse(f"the janitor's {LIMIT} is {value!r}, not a positive number")
    if rest:
        refuse(f"the janitor's args carry {rest}, beyond the token cleanup")


def main():
    if len(sys.argv) != 2:
        refuse("usage: hydra-janitor.py RENDERED_MANIFEST")
    documents = objects(sys.argv[1])

    deployment = one(documents, "Deployment", SERVER, ORY)
    server_pod = deployment["spec"]["template"]["spec"]
    servers = [entry for entry in server_pod.get("containers") or [] if entry["name"] == SERVER]
    if len(servers) != 1:
        refuse(f"the {SERVER} Deployment has {len(servers)} containers named {SERVER}")
    server = servers[0]

    cronjob = one(documents, "CronJob", JANITOR, ORY)
    template = cronjob["spec"]["jobTemplate"]["spec"]["template"]
    pod = template["spec"]
    containers = pod.get("containers") or []
    if len(containers) != 1 or pod.get("initContainers"):
        refuse(f"{JANITOR} runs {len(containers)} containers and initContainers; this gate reads one container")
    janitor = containers[0]

    # 1. The server's image, digest included.
    if janitor.get("image") != server.get("image") or "@sha256:" not in (janitor.get("image") or ""):
        refuse(
            f"the janitor runs {janitor.get('image')!r}, and the {SERVER} container runs "
            f"{server.get('image')!r}"
        )

    # 2. The server's ConfigMap, under its rendered name, as `--config`.
    served = config_map(server_pod, server, config_path(server))
    path = config_path(janitor)
    mounted = config_map(pod, janitor, path)
    if mounted != served:
        refuse(f"the janitor's {CONFIG} reads ConfigMap {mounted}, and the {SERVER} Deployment mounts {served}")
    data = one(documents, "ConfigMap", mounted, ORY).get("data") or {}
    if path.name not in data:
        refuse(f"ConfigMap {mounted} carries no {path.name}, which the janitor's {CONFIG} names")

    # 3. The serving role's DSN, from the environment.
    if janitor.get("envFrom"):
        refuse("the janitor reads envFrom, which this gate cannot hold to one DSN")
    variable, secret, key = DSN
    entries = [item for item in janitor.get("env") or [] if item["name"] == variable]
    reference = (entries[0].get("valueFrom") or {}).get("secretKeyRef") or {} if len(entries) == 1 else {}
    if (reference.get("name"), reference.get("key")) != (secret, key):
        refuse(f"the janitor's {variable} is not Secret {secret} key {key}")

    # 4. Only the token cleanup.
    held_arguments(janitor)

    # 5. Admitted to PostgreSQL, and selected by no Service.
    labels = template["metadata"].get("labels") or {}
    label, value = POSTGRES_CLIENT
    if labels.get(label) != value:
        refuse(f"the janitor's pod does not carry {label}={value}, so {POSTGRES_POLICY} refuses it")
    policy = one(documents, "NetworkPolicy", POSTGRES_POLICY, CONTROL)
    admitted = any(
        (peer.get("namespaceSelector") or {}).get("matchLabels", {}).get(NAMESPACE_LABEL) == ORY
        and selects(peer.get("podSelector") or {}, labels)
        for element in policy["spec"].get("ingress") or []
        for peer in element.get("from") or []
    )
    if not admitted:
        refuse(f"no `{ORY}` arm of {POSTGRES_POLICY} selects the janitor's pod")
    for service in documents:
        if service.get("kind") != "Service" or service["metadata"].get("namespace") != ORY:
            continue
        chosen = service["spec"].get("selector") or {}
        if chosen and selects({"matchLabels": chosen}, labels):
            refuse(
                f"Service {service['metadata']['name']} selects the janitor's pod, and would "
                "send its clients to it while it ran"
            )


if __name__ == "__main__":
    main()
