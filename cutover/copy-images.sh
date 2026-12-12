#!/usr/bin/env bash
# Copy images into the Container Registry at the digests gtr runs them at
# (cutover/README.md, "Data: images").
#
#     copy-images.sh --to <registry> --from <registry> [--from <registry>]... [--apply] < images.txt
#
# images.txt is images.py's: one `<repository>@sha256:<digest>` a line. For
# each, an image already in --to at that digest is left; otherwise the first
# --from that has it is copied from, by `crane copy`, every platform of an
# index with it, and the copy is read back at the same digest. One no --from
# has is reported and the run fails, after the rest are copied. Without
# --apply it reads both sides and prints what it would copy.
#
# crane signs in as `crane auth login` left it; gtr's registries are reached
# through `kubectl port-forward` on 127.0.0.1, which crane speaks HTTP to.
set -o errexit -o nounset -o pipefail

usage() { sed -n 's/^#     //p' "$0" >&2; exit 2; }
to= apply=
from=()
while [ $# -gt 0 ]; do
  case $1 in
    --to) to=${2:?}; shift 2 ;;
    --from) from+=("${2:?}"); shift 2 ;;
    --apply) apply=1; shift ;;
    *) usage ;;
  esac
done
[ -n "$to" ] && [ ${#from[@]} -gt 0 ] || usage

present=0 copied=0 missing=()
while read -r image; do
  [ -n "$image" ] || continue
  [[ $image =~ ^[a-z0-9._/-]+@sha256:[0-9a-f]{64}$ ]] || { echo "copy-images.sh: not repository@digest: $image" >&2; exit 1; }
  digest=${image#*@}
  if [ "$(crane digest "$to/$image" 2>/dev/null)" = "$digest" ]; then
    present=$((present + 1))
    continue
  fi
  source=
  for registry in "${from[@]}"; do
    if [ "$(crane digest "$registry/$image" 2>/dev/null)" = "$digest" ]; then source=$registry; break; fi
  done
  if [ -z "$source" ]; then
    echo "missing: $image is in no --from registry" >&2
    missing+=("$image")
    continue
  fi
  echo "+ crane copy $source/$image $to/$image"
  [ -n "$apply" ] || continue
  crane copy "$source/$image" "$to/$image"
  [ "$(crane digest "$to/$image")" = "$digest" ] || { echo "copy-images.sh: $to/$image does not read back at $digest" >&2; exit 1; }
  copied=$((copied + 1))
done

[ -n "$apply" ] || echo "# dry run: --apply copies"
echo "# $present already present, $copied copied, ${#missing[@]} missing"
[ ${#missing[@]} = 0 ]
