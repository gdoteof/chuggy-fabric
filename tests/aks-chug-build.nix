# The orchestrator's own build, cluster/aks/chug-build/, rendered with
# `kubectl kustomize` and held with its run file and infra/azure/chug.tf.
# What it holds, and why, is aks-chug-build.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-chug-build" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-chug-build.py} ${../.}
  touch "$out"
''
