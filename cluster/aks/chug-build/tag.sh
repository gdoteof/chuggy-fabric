#!/bin/sh
# The commit's tag, written once, from the digest the `push` step left in
# PUSHED: image.sh's `index` for the one platform, linux/arm64, which reads
# that digest as ARM64. A tag already there is the answer, and nothing is
# written (image.sh).
set -eu

: "${PUSHED:?}"
[ -f "$PUSHED" ] && [ ! -L "$PUSHED" ] || {
  echo "tag: the push left no digest in $PUSHED" >&2
  exit 1
}
ARM64=$(cat "$PUSHED")
export ARM64
exec /bin/sh /scripts/image.sh index
