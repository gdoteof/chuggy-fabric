# SpiceDB on AKS, over every layer cluster/aks/flux/ declares, rendered as
# kustomize-controller renders it, chuggy's release included. What it holds,
# and why, is spicedb.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-spicedb" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./spicedb.py} ${../.}
  touch "$out"
''
