# infra/cloudflare/backup-bucket.sh, run against a fake Cloudflare, Key Vault
# and docker under nixpkgs' bash. The cases, and what they cannot show, are in
# backup-bucket.py's header.
{ pkgs }:

pkgs.runCommand "chuggy-backup-bucket" {
  nativeBuildInputs = [ pkgs.python3 pkgs.jq ];
} ''
  set -eu
  mkdir work
  python3 -I ${./backup-bucket.py} ${../.} ${pkgs.bash}/bin/bash "$PWD/work"
  touch "$out"
''
