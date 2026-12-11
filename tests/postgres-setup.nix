# The AKS `postgres-setup` layer: what runs in the one namespace the Postgres
# administrator's password is written into, and its Ory Job's script, run as
# the rendered pod gives it against a PostgreSQL started inside the build and
# made to answer as Azure's does. What it holds, and why, is
# postgres-setup.py's header.
#
# `postgresql_17` because it is the newest major this nixpkgs pins; the Job
# runs 18's psql against Azure's 18.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-postgres-setup" {
  nativeBuildInputs = [ pkgs.kubectl python pkgs.postgresql_17 ];
} ''
  set -eu
  mkdir work
  python3 ${./postgres-setup.py} ${../.} ${./aks-tofu-output.json} "$PWD/work" ||
    { cat work/*/server.log >&2 || true; exit 1; }
  touch "$out"
''
