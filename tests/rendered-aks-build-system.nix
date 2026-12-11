# What `kubectl kustomize` renders from `cluster/aks/build-system`, as one
# file, unsubstituted: each `${NAME}` is left as Flux's to write. It names
# files elsewhere in the tree, as kustomize-controller builds it.
{ pkgs }:

pkgs.runCommand "chuggy-rendered-aks-build-system" {
  nativeBuildInputs = [ pkgs.kubectl ];
} ''
  set -eu
  kubectl kustomize --load-restrictor LoadRestrictionsNone ${../.}/cluster/aks/build-system > "$out"
  test -s "$out"
''
