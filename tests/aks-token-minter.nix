# The AKS token minter's script, run against an API server, Entra, a Key Vault
# and GitHub that are this build's own. The cases are aks-token-minter.py's
# header.
{ pkgs }:

pkgs.runCommand "chuggy-aks-token-minter" {
  nativeBuildInputs = [ pkgs.python3 pkgs.openssl ];
} ''
  set -eu
  python3 ${./aks-token-minter.py} ${../cluster/aks/github-app-token-minter/minter.py} ${../cluster/aks/github-app-token-minter/tokens.json}
  touch "$out"
''
