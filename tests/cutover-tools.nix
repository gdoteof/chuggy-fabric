# The cutover's scripts but its Postgres one, against stand-ins for kubectl,
# az, crane, Hydra's admin API and Cloudflare's: what each holds is
# cutover-tools.py's header. The repository is copied so the scripts'
# `#!/usr/bin/env` lines can be pointed into the store.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-cutover-tools" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  cp -R ${../.} root
  chmod -R u+w root
  patchShebangs root/cutover
  python3 ${./cutover-tools.py} "$PWD/root" "$PWD/work"
  touch "$out"
''
