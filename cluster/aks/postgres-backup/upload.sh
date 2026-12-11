#!/bin/sh
# Upload the one sealed copy in $SEALED_DIR to $BUCKET under $PREFIX, as the
# rclone remote `r2` the environment configures. `--immutable` refuses to
# replace an object of the same name with different content; the bucket's
# lock refuses it regardless (README.md, "Postgres backup").
#
# Once it is stored, $RECEIPT says so for `report`: one line, the object's key
# in the bucket and its size in bytes. Nothing is written there on a failure.
set -eu

: "${SEALED_DIR:?}" "${BUCKET:?}" "${PREFIX:?}" "${RECEIPT:?}"

refuse() { echo "upload: $*" >&2; exit 1; }

set -- "$SEALED_DIR"/*.tar.age
[ $# -eq 1 ] && [ -f "$1" ] || refuse "$SEALED_DIR does not hold exactly one sealed copy"
name=$(basename "$1")
size=$(stat -c %s "$1")
rclone --quiet copyto --immutable "$1" "r2:$BUCKET/$PREFIX$name"
printf '%s %s\n' "$PREFIX$name" "$size" > "$RECEIPT"
echo "upload: $PREFIX$name"
