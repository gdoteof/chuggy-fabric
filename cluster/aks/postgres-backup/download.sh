#!/bin/sh
# Download the newest sealed copy under $PREFIX in $BUCKET into $SEALED_DIR.
# Copies are named for the UTC second their dump began, so the newest is the
# last name in order.
set -eu

: "${SEALED_DIR:?}" "${BUCKET:?}" "${PREFIX:?}"

refuse() { echo "download: $*" >&2; exit 1; }

list=$(rclone --quiet lsf --files-only --include '*.tar.age' "r2:$BUCKET/$PREFIX")
newest=$(printf '%s\n' "$list" | sort | tail -n 1)
[ -n "$newest" ] || refuse "r2:$BUCKET/$PREFIX holds no copy"
rclone --quiet copyto "r2:$BUCKET/$PREFIX$newest" "$SEALED_DIR/$newest"
echo "download: $PREFIX$newest"
