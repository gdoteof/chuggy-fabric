# The Postgres backup on AKS and its restore, run as the rendered pods give
# them against a PostgreSQL and an `rclone serve s3` started inside the build.
# What is the render's and what is this suite's, and the cases, are in
# postgres-backup.py's header.
#
# `postgresql_17` because it is the newest major this nixpkgs pins; the pods
# run 18's clients.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-postgres-backup" {
  nativeBuildInputs = [
    pkgs.kubectl python pkgs.postgresql_17 pkgs.age pkgs.rclone pkgs.bash pkgs.coreutils
  ];
} ''
  set -eu
  mkdir work
  python3 ${./postgres-backup.py} ${../.} ${./aks-tofu-output.json} "$PWD/work" ||
    { cat work/pods/*/output.log work/server.log work/store.log >&2 || true; exit 1; }
  touch "$out"
''
