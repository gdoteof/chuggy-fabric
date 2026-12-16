# Keto's connection pool on AKS: its server's DSN names it, as the kubelet
# expands that DSN from the ExternalSecret's template, and no other Ory DSN or
# the Secret does. What it holds, and why, is aks-keto-pool.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-keto-pool" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-keto-pool.py} ${../.}
  touch "$out"
''
