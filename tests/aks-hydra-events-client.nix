# The orchestrator's OAuth2 client at Hydra, cluster/aks/ory/chug-events-*,
# rendered with every AKS layer by `kubectl kustomize`, and its script run
# against a stand-in API server and Hydra. What it holds, and why, is
# aks-hydra-events-client.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-hydra-events-client" {
  nativeBuildInputs = [ pkgs.kubectl python pkgs.openssl ];
} ''
  set -eu
  python3 ${./aks-hydra-events-client.py} ${../.}
  touch "$out"
''
