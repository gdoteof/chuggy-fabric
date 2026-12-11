#!/bin/sh
# Upload the one sealed copy in $SEALED_DIR to $BUCKET under $PREFIX, as the
# rclone remote `r2` the environment configures. `--immutable` refuses to
# replace an object of the same name with different content; the bucket's
# lock refuses it regardless (README.md, "Postgres backup").
set -eu

: "${SEALED_DIR:?}" "${BUCKET:?}" "${PREFIX:?}"

refuse() { echo "upload: $*" >&2; exit 1; }

set -- "$SEALED_DIR"/*.tar.age
[ $# -eq 1 ] && [ -f "$1" ] || refuse "$SEALED_DIR does not hold exactly one sealed copy"
name=$(basename "$1")
rclone --quiet copyto --immutable "$1" "r2:$BUCKET/$PREFIX$name"
echo "upload: $PREFIX$name"
