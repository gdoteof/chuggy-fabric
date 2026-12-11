# The AKS build system, cluster/aks/build-system/, rendered with
# `kubectl kustomize` and held with its run files and README.md. What it
# holds, and why, is aks-build-system.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-build-system" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-build-system.py} ${../.}
  touch "$out"
''
