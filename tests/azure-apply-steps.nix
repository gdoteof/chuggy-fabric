# The applier's step scripts under cluster/aks/azure-apply, run by
# azure-apply-steps.py against a terraform, a timeout and a kubectl of its own.
# What it holds and what it cannot show are in that file's header.
#
# `dash` because it is `sh` in the Debian image plan.sh, apply.sh and
# render.sh run in, and `busybox` because it is the Alpine image's, where
# settings.sh runs.
{ pkgs }:

pkgs.runCommand "chuggy-azure-apply-steps" {
  nativeBuildInputs = [ pkgs.python3 ];
} ''
  set -eu
  mkdir work
  python3 -I ${./azure-apply-steps.py} ${../.} ${pkgs.dash}/bin/dash ${pkgs.busybox}/bin/sh "$PWD/work"
  touch "$out"
''
