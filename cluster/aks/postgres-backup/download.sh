#!/bin/sh
# Download the newest sealed copy under $PREFIX in $BUCKET into $SEALED_DIR.
#
# NEWEST BY WHEN R2 RECEIVED IT, NOT BY ITS NAME. A copy is named for the UTC
# second its dump began, but whoever uploads chooses the name, and a stolen R2
# credential can upload (README.md, "Postgres backup"). The time read here is
# the object's Last-Modified, which R2 sets on receipt: without
# `--use-server-modtime` rclone reads the mtime the uploader writes into the
# object's metadata instead. The newest copy is refused unless its name is a
# UTC second at most $CLOCK_SKEW_SECONDS after R2 received it and at most
# $MAX_UPLOAD_SECONDS before, the longest a backup run lasts. So a copy named
# for a time to come cannot pass as the newest, nor one named for a past day.
set -eu

: "${SEALED_DIR:?}" "${BUCKET:?}" "${PREFIX:?}" "${MAX_UPLOAD_SECONDS:?}" "${CLOCK_SKEW_SECONDS:?}"

refuse() { echo "download: $*" >&2; exit 1; }

# `<received, unix seconds>;<name>`, oldest first.
list=$(rclone --quiet lsf --files-only --use-server-modtime --format tp --time-format unix \
  --include '*.tar.age' "r2:$BUCKET/$PREFIX" | sort -t ';' -k 1,1n -k 2,2)
[ -n "$list" ] || refuse "r2:$BUCKET/$PREFIX holds no copy"

# The last three, so that a copy no backup run wrote shows beside the newest.
printf '%s\n' "$list" | tail -n 3 | while IFS=';' read -r received name; do
  echo "download: $PREFIX$name, received $(date -u -d "@$received" +%Y%m%dT%H%M%SZ)"
done

newest=$(printf '%s\n' "$list" | tail -n 1)
received=${newest%%;*}
name=${newest#*;}
stamp=${name%.tar.age}
printf '%s\n' "$stamp" | grep -Eq '^[0-9]{8}T[0-9]{6}Z$' ||
  refuse "the newest copy, $name, is not named for a UTC second"
taken=$(date -u -d "$(printf '%s\n' "$stamp" |
  sed -E 's/^(....)(..)(..)T(..)(..)(..)Z$/\1-\2-\3 \4:\5:\6/')" +%s)
[ "$taken" -le $((received + CLOCK_SKEW_SECONDS)) ] ||
  refuse "the newest copy, $name, is named for a time after R2 received it: no backup run wrote it"
[ $((received - taken)) -le "$MAX_UPLOAD_SECONDS" ] ||
  refuse "the newest copy, $name, reached R2 $((received - taken)) seconds after its name: no backup run wrote it"

rclone --quiet copyto "r2:$BUCKET/$PREFIX$name" "$SEALED_DIR/$name"
echo "download: $PREFIX$name"
