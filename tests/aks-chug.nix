# The orchestrator's layers, cluster/aks/chug/, chug-migrate/, chug-effects/
# and chug-api/, rendered with `kubectl kustomize` and held with their Flux
# objects, their Secret's mapping, whose template is run in helm, and
# infra/azure/chug.tf. What it holds, and why, is aks-chug.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-chug" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-chug.py} ${../.} ${pkgs.kubernetes-helm}/bin/helm
  touch "$out"
''
