# The cutover's move of gtr's six databases to Azure's Postgres server:
# cutover/postgres.sh and cutover/azure-postgres.sh, run against a server
# started as gtr's is and one made to answer as Azure's does. What it holds is
# cutover-postgres.py's header. The repository is copied so the scripts'
# `#!/usr/bin/env` lines can be pointed into the store.
#
# `postgresql_17`, as postgres-setup.nix argues: the newest major this nixpkgs
# pins. The cutover itself dumps with gtr's 18.3 and restores with 18.4.
{ pkgs }:

pkgs.runCommand "chuggy-cutover-postgres" {
  nativeBuildInputs = [ pkgs.python3 pkgs.postgresql_17 ];
} ''
  set -e
  cp -R ${../.} root
  chmod -R u+w root
  # patchShebangs reads variables it does not set, so it runs before `set -u`.
  patchShebangs root/cutover
  set -u
  python3 ${./cutover-postgres.py} "$PWD/root" "$PWD/work" ||
    { cat work/*/server.log >&2 || true; exit 1; }
  touch "$out"
''
