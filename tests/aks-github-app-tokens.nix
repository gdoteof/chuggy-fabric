# The AKS cluster's GitHub App tokens, minted by the `github-app-token-minter`
# layer, against the ones gtr's host mints. What it holds, and why, is
# aks-github-app-tokens.py's header.
#
# The host's Apps and tokens are handed over as JSON rather than restated, as
# tests/worker-admit-token.nix hands them, so AKS's tokens are held to the
# entries the pods' own checks hold.
{ pkgs, host }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
  tokens = host.config.chuggy.githubAppTokens;
in
pkgs.runCommand "chuggy-aks-github-app-tokens" {
  nativeBuildInputs = [ pkgs.kubectl python ];
  host = builtins.toJSON { inherit (tokens) apps tokens; };
  passAsFile = [ "host" ];
} ''
  set -eu
  python3 ${./aks-github-app-tokens.py} "$hostPath" ${../.}
  touch "$out"
''
