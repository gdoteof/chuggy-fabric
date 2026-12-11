#!/usr/bin/env python3
"""Refuse a Terraform layer that would take a provider or a CLI nobody chose.

    terraform-pins.py <repository root>

A LAYER IS A DIRECTORY UNDER infra/ WITH .tf FILES, and each has a
versions.tf and a .terraform.lock.hcl. Its versions.tf alone says what it
requires: `required_version` or `required_providers` in another of its files
is refused.

EVERY PROVIDER IS ONE VERSION, THE LOCK'S. Each `required_providers` entry is
one version (`= X.Y.Z` or `X.Y.Z`), and the lock holds that provider, at its
full address, at that version, with its hashes, and holds no provider the layer
does not require, from any registry. `terraform init -upgrade` then cannot move
one, and an upgrade is a change to both files in one pull request.

THE CLI HAS A CEILING. `required_version` is `>= A.B, <= X.Y.Z`, so an honest
newer Terraform refuses to run here until a change moves the ceiling.

What this cannot see is a lock that gains hashes at an unchanged version, as
`terraform init` without `-lockfile=readonly` writes when the registry's
checksums list more: that shows in the lock's diff.
"""

import re
import sys
from pathlib import Path

DEFAULT_HOST = "registry.terraform.io"
VERSION = r"\d+\.\d+\.\d+"
EXACT = re.compile(rf"=?\s*({VERSION})")
CEILING = re.compile(rf">= \d+\.\d+(?:\.\d+)?, <= {VERSION}")
LOCKED = re.compile(r'provider "([^"]+)" \{(.*?)\n\}', re.S)

root = Path(sys.argv[1])
failures = []


def refuse(message):
    failures.append(message)


def uncommented(text):
    """HCL without its comments; none of these files has `#` or `//` in a string."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"(#|//).*", "", text)


def address(source):
    parts = source.split("/")
    return "/".join([DEFAULT_HOST, *parts]) if len(parts) == 2 else source


def braced(text, start):
    """The text inside the braces that open at or after `start`."""
    open_at = text.index("{", start)
    depth = 0
    for i in range(open_at, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[open_at + 1 : i]
    return text[open_at + 1 :]


layers = sorted({tf.parent for tf in (root / "infra").rglob("*.tf") if ".terraform" not in tf.parts})
if not layers:
    refuse("no Terraform layer under infra/")

for layer_dir in layers:
    layer = str(layer_dir.relative_to(root))
    versions_tf = layer_dir / "versions.tf"
    lock_file = layer_dir / ".terraform.lock.hcl"
    if not versions_tf.is_file() or not lock_file.is_file():
        refuse(f"{layer}: no versions.tf or .terraform.lock.hcl")
        continue

    for tf in sorted(layer_dir.glob("*.tf")):
        if tf.name != "versions.tf" and re.search(r"\brequired_(version|providers)\b", uncommented(tf.read_text())):
            refuse(f"{layer}: {tf.name} says what the layer requires, which versions.tf alone says")

    versions = uncommented(versions_tf.read_text())
    clis = re.findall(r'\brequired_version\s*=\s*"([^"]*)"', versions)
    if len(clis) != 1 or not CEILING.fullmatch(clis[0]):
        refuse(f"{layer}: required_version is not one `>= A.B, <= X.Y.Z`: {clis}")

    blocks = [m.end() for m in re.finditer(r"\brequired_providers\s*(?=\{)", versions)]
    if len(blocks) != 1:
        refuse(f"{layer}: versions.tf has {len(blocks)} required_providers blocks, not one")
    required = {}
    for name, body in re.findall(r"(\w+)\s*=\s*\{([^{}]*)\}", braced(versions, blocks[0]) if blocks else ""):
        source = re.search(r'\bsource\s*=\s*"([^"]+)"', body)
        constraint = re.search(r'\bversion\s*=\s*"([^"]*)"', body)
        full = address(source.group(1) if source else f"hashicorp/{name}")
        exact = constraint and EXACT.fullmatch(constraint.group(1).strip())
        if not exact:
            refuse(f"{layer}: {full} is {constraint and constraint.group(1)!r}, not one version")
        required[full] = exact and exact.group(1)
    if not required:
        refuse(f"{layer}: versions.tf requires no provider")

    locked = {}
    for full, body in LOCKED.findall(lock_file.read_text()):
        version = re.search(r'^\s*version\s*=\s*"([^"]+)"', body, re.M)
        locked[full] = version and version.group(1)
        if not re.search(r'"zh:[0-9a-f]{64}"', body):
            refuse(f"{layer}: the lock holds {full} without its release hashes")

    for full, version in required.items():
        if full not in locked:
            refuse(f"{layer}: the lock does not hold {full}")
        elif version and locked[full] != version:
            refuse(f"{layer}: {full} is pinned to {version} and locked at {locked[full]}")
    for full in locked.keys() - required.keys():
        refuse(f"{layer}: the lock holds {full}, which versions.tf does not require")

for failure in failures:
    print(f"terraform pins: {failure}", file=sys.stderr)
if failures:
    sys.exit(1)
names = ", ".join(str(layer.relative_to(root)) for layer in layers)
print(f"terraform pins: {names} take one version of each provider and a CLI with a ceiling")
