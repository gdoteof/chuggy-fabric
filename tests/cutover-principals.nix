# The cutover's move of principals from gtr's issuer to AKS's:
# cutover/principals.sql against a server made to answer as Azure's does,
# cutover/keto-principals.py against a stand-in for Keto, and principals.sh
# with kubectl stood in for. What it holds is cutover-principals.py's
# header. The repository is copied so the scripts' `#!/usr/bin/env` lines can
# be pointed into the store.
#
# `postgresql_17`, as cutover-postgres.nix argues.
{ pkgs }:

pkgs.runCommand "chuggy-cutover-principals" {
  nativeBuildInputs = [ pkgs.python3 pkgs.postgresql_17 ];
} ''
  set -e
  cp -R ${../.} root
  chmod -R u+w root
  # patchShebangs reads variables it does not set, so it runs before `set -u`.
  patchShebangs root/cutover
  set -u
  python3 ${./cutover-principals.py} "$PWD/root" "$PWD/work" ||
    { cat work/server.log >&2 || true; exit 1; }
  touch "$out"
''
