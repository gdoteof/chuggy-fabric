#!/usr/bin/env python3
"""Refuse an entry with no value in a flow mapping of any YAML file under
cluster/aks/, read off the files themselves.

    aks-flow-mappings.py <repository root>

A COMMA IN A FLOW MAPPING ENDS ITS ENTRY. In `{ name: image, description:
The image, with no tag. }` the description is `The image` and `with no tag.`
is a key with no value, which kustomize renders and the API server's schema
refuses, and with it every object of the layer. Whatever the words after the
comma, one or several, they are an entry with no value, and no manifest here
means one: a value that holds a comma is quoted.

WHAT THIS CANNOT SEE: a block mapping's plain scalar that reads otherwise than
it looks, which tests/aks-entry-point.py refuses where it leaves whitespace in
a rendered key.
"""

import sys
from pathlib import Path

import yaml

ROOT = Path(sys.argv[1])
failures = []
files = sorted([*(ROOT / "cluster" / "aks").rglob("*.yaml"), *(ROOT / "cluster" / "aks").rglob("*.yml")])


def walk(node, path):
    if isinstance(node, yaml.MappingNode):
        for key, value in node.value:
            if (
                node.flow_style
                and isinstance(value, yaml.ScalarNode)
                and value.tag == "tag:yaml.org,2002:null"
                and value.value == ""
            ):
                failures.append(
                    f"{path.relative_to(ROOT)}:{key.start_mark.line + 1}: `{key.value}` is an entry with no value in a flow mapping; quote the value before it if it holds a comma"
                )
            walk(key, path)
            walk(value, path)
    elif isinstance(node, yaml.SequenceNode):
        for item in node.value:
            walk(item, path)


for path in files:
    try:
        for document in yaml.compose_all(path.read_text(), Loader=yaml.SafeLoader):
            walk(document, path)
    except yaml.YAMLError as error:
        failures.append(f"{path.relative_to(ROOT)}: does not parse: {error}")

if not files:
    failures.append("no YAML found under cluster/aks/")
if failures:
    print("\n".join(failures), file=sys.stderr)
    raise SystemExit(1)
print(f"AKS flow mappings: {len(files)} files, every entry with a value")
