# The AKS cluster's Secrets: every one its workloads read is written from the
# Key Vault, under the names and keys gtr's workloads read, and the README's
# table is that mapping. What it holds, and why, is aks-secrets.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-secrets" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-secrets.py} ${../.}
  touch "$out"
''
