# The orchestrator's workload, cluster/aks/chug/, rendered with
# `kubectl kustomize` and held with its Secret's mapping and
# infra/azure/chug.tf. What it holds, and why, is aks-chug.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-chug" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-chug.py} ${../.}
  touch "$out"
''
