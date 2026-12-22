# The identity service, cluster/aks/identity/, rendered with every AKS layer by
# `kubectl kustomize`: `serve` sees only the app's URL, and the door's pods
# alone are let in.
# What it holds, and why, is aks-identity.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-identity" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-identity.py} ${../.}
  touch "$out"
''
