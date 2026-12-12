#!/usr/bin/env python3
"""List every image production names, by repository and digest, for
copy-images.sh to copy into the Container Registry (cutover/README.md, "Data:
images").

    images.py <file or directory>... > images.txt

Each argument is read as text, a directory every file under it, and every
`registry.chuggy.internal/<repository>[:<tag>]@sha256:<digest>` in it is listed
once, as `<repository>@sha256:<digest>`, sorted. What the runbook gives it:

- the workloads gtr runs, as `kubectl get -A -o json` gives them, which carry
  every image the release Flux applies there names, and the scheduler's
  settings, which name every image it offers, `chuggy/worker-generic`
  included;
- AKS's workloads the same way, and the release AKS's `chuggy-release`
  source holds, pulled: the scheduler that runs after the switch is that
  release's, and it may offer a worker digest gtr's release does not;
- chuggy's database as text (`pg_restore --file=-` of postgres.sh's dump),
  where each stored assignment pins the image it ran.

The all-zero digest is the placeholder cluster/chuggy names and nothing runs;
it is skipped. A reference by tag alone names no digest to copy at, and is
reported rather than listed, with where it was found: in a `kubectl get -o
json` list, the object and the field; in any other file, the line.
"""
import json
import os
import re
import sys

REFERENCE = re.compile(
    r"registry\.chuggy\.internal/([a-z0-9]+(?:[._/-][a-z0-9]+)*)(?::([\w][\w.-]{0,127}))?(?:@sha256:([0-9a-f]{64}))?")
PLACEHOLDER = "0" * 64


def files(paths):
    for path in paths:
        if os.path.isdir(path):
            for root, _, names in os.walk(path):
                for name in sorted(names):
                    yield os.path.join(root, name)
        else:
            yield path


def leaves(value, field):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield from leaves(inner, field + [str(key)])
    elif isinstance(value, list):
        for index, inner in enumerate(value):
            yield from leaves(inner, field + [str(index)])
    elif isinstance(value, str):
        yield field, value


def places(path, text):
    """Each reference in one file, with where it is: the object and field of a
    `kubectl get -o json` list, else the line. A file names one place for every
    object, so a workload is never hidden behind another one in the same file."""
    try:
        listing = json.loads(text)
    except ValueError:
        listing = None
    if isinstance(listing, dict) and isinstance(listing.get("items"), list):
        for item in listing["items"]:
            metadata = (item.get("metadata") if isinstance(item, dict) else None) or {}
            kind = item.get("kind", "?") if isinstance(item, dict) else "?"
            owner = f"{kind} {metadata.get('namespace', '')}/{metadata.get('name', '?')}"
            for field, value in leaves(item, []):
                for match in REFERENCE.finditer(value):
                    yield match, f"{path}: {owner} .{'.'.join(field)}"
        return
    for number, line in enumerate(text.splitlines(), 1):
        for match in REFERENCE.finditer(line):
            yield match, f"{path}:{number}"


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__.split("\n\n")[1])
    found, tagged = {}, set()
    for path in files(sys.argv[1:]):
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        # Digests from the raw text as well as the parsed objects, so a
        # reference only one of them reads is listed all the same.
        matches = [(match, path) for match in REFERENCE.finditer(text)] + list(places(path, text))
        # A tag-alone reference is reported where the parsed objects place it,
        # and against the file alone only if they do not.
        placed, unplaced = set(), set()
        for match, place in matches:
            repository, tag, digest = match.groups()
            if digest is None:
                reference = f"{repository}:{tag}" if tag else repository
                if place != path:
                    tagged.add((reference, place))
                    placed.add(reference)
                else:
                    unplaced.add(reference)
            elif digest != PLACEHOLDER:
                found.setdefault(f"{repository}@sha256:{digest}", set()).add(path)
        tagged.update((reference, path) for reference in unplaced - placed)
    for reference in sorted(found):
        print(reference)
    for reference, path in sorted(tagged):
        print(f"images.py: by tag alone, not listed: {reference} in {path}", file=sys.stderr)
    repositories = sorted({r.split("@")[0] for r in found})
    print(f"images.py: {len(found)} images in {len(repositories)} repositories: {' '.join(repositories)}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
