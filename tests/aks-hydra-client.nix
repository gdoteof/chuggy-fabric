# The chug CLI's OAuth2 client at Hydra, cluster/aks/ory/chug-client.*,
# rendered with its layer by `kubectl kustomize`, and its script run against a
# stand-in Hydra. What it holds, and why, is aks-hydra-client.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-hydra-client" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-hydra-client.py} ${../.}
  touch "$out"
''
