# The AKS layer the nightly plan of infra/cloudflare stands in,
# cluster/aks/drift/, rendered with `kubectl kustomize` beside every other
# layer the entry point declares, and its two scripts run. What it holds, and
# why, is aks-drift.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-drift" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  mkdir work
  python3 ${./aks-drift.py} ${../.} ${pkgs.busybox}/bin "$PWD/work"
  touch "$out"
''
