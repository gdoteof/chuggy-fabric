#!/bin/sh
# Put age at $TOOLS_DIR/age/age, from its release at a version and a SHA-256 pinned
# here for each architecture the cluster's nodes run, since no image of it is
# published. A download whose hash differs is refused.
set -eu

: "${TOOLS_DIR:?}"
version=v1.4.0

case $(uname -m) in
  x86_64) arch=amd64 sum=63d2f666efd5456eff86c956449ecb322f2b6eb6c5a5af4714ebb318650867cd ;;
  aarch64) arch=arm64 sum=2d6f8a8c3eb30f365103993601a71fce71e57eeccf6a4c43c42192f899eab436 ;;
  *) echo "fetch-age: no age build is pinned for $(uname -m)" >&2; exit 1 ;;
esac

archive="$TOOLS_DIR/age.tar.gz"
rclone --quiet copyurl \
  "https://github.com/FiloSottile/age/releases/download/$version/age-$version-linux-$arch.tar.gz" \
  "$archive"
echo "$sum  $archive" | sha256sum -c -
tar -xzf "$archive" -C "$TOOLS_DIR" age/age
rm "$archive"
"$TOOLS_DIR/age/age" --version
