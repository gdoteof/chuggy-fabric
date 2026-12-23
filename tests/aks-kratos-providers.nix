{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
in
pkgs.runCommand "chuggy-aks-kratos-providers" {
  nativeBuildInputs = [ pkgs.kubectl pkgs.go-jsonnet python ];
} ''
  set -eu
  python3 ${./aks-kratos-providers.py} ${../.}
  touch "$out"
''
