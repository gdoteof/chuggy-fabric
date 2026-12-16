# The AKS cluster's Flux entry point, cluster/aks/, rendered with
# `kubectl kustomize` and substituted from the settings cluster/aks/settings.py
# renders out of tests/aks-tofu-output.json. What it holds, and why, is
# aks-entry-point.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ps.jmespath ]);
in
pkgs.runCommand "chuggy-aks-entry-point" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-entry-point.py} ${../.} ${./aks-tofu-output.json}
  touch "$out"
''
