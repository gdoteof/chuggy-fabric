#!/usr/bin/env python3
"""Refuse a Terraform layer that would take a provider or a CLI nobody chose.

    terraform-pins.py <repository root>

EVERY PROVIDER IS ONE VERSION, THE LOCK'S. Each `required_providers` entry in
a layer's versions.tf (infra/azure, infra/cloudflare) is `= X.Y.Z`, and the
layer's .terraform.lock.hcl holds that provider at that version, with its
hashes, and holds no provider the layer does not require. `terraform init
-upgrade` then cannot move one, and an upgrade is a change to both files in
one pull request.

THE CLI HAS A CEILING. `required_version` is `>= A.B, <= X.Y.Z`, so a newer
Terraform refuses to run here until a change moves the ceiling.
"""

import re
import sys
from pathlib import Path

LAYERS = ["infra/azure", "infra/cloudflare"]
EXACT = re.compile(r"= (\d+\.\d+\.\d+)")
CEILING = re.compile(r">= \d+\.\d+(?:\.\d+)?, <= \d+\.\d+\.\d+")
REQUIRED = re.compile(
    r'(\w+)\s*=\s*\{\s*source\s*=\s*"([^"]+)"\s*version\s*=\s*"([^"]+)"\s*\}'
)
LOCKED = re.compile(r'provider "registry\.terraform\.io/([^"]+)" \{(.*?)\n\}', re.S)

root = Path(sys.argv[1])
failures = []


def refuse(message):
    failures.append(message)


for layer in LAYERS:
    versions = (root / layer / "versions.tf").read_text()
    lock = (root / layer / ".terraform.lock.hcl").read_text()

    cli = re.search(r'required_version\s*=\s*"([^"]+)"', versions)
    if not cli or not CEILING.fullmatch(cli.group(1)):
        refuse(f"{layer}: required_version is not `>= A.B, <= X.Y.Z`: {cli and cli.group(1)!r}")

    block = re.search(r"required_providers\s*\{(.*?)\n  \}", versions, re.S)
    required = {}
    for name, source, constraint in REQUIRED.findall(block.group(1) if block else ""):
        exact = EXACT.fullmatch(constraint)
        if not exact:
            refuse(f"{layer}: {source} is {constraint!r}, not one version")
        required[source] = exact and exact.group(1)
    if not required:
        refuse(f"{layer}: versions.tf requires no provider")

    locked = {}
    for source, body in LOCKED.findall(lock):
        version = re.search(r'^\s*version\s*=\s*"([^"]+)"', body, re.M)
        locked[source] = version and version.group(1)
        if not re.search(r'"zh:[0-9a-f]{64}"', body):
            refuse(f"{layer}: the lock holds {source} without its release hashes")

    for source, version in required.items():
        if source not in locked:
            refuse(f"{layer}: the lock does not hold {source}")
        elif version and locked[source] != version:
            refuse(f"{layer}: {source} is pinned to {version} and locked at {locked[source]}")
    for source in locked.keys() - required.keys():
        refuse(f"{layer}: the lock holds {source}, which versions.tf does not require")

for failure in failures:
    print(f"terraform pins: {failure}", file=sys.stderr)
if failures:
    sys.exit(1)
print(f"terraform pins: {', '.join(LAYERS)} take one version of each provider and a CLI no newer than their ceiling")
