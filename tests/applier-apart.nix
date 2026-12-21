# What a run applies to production is changed on the plan `azure` alone, and
# never with what applies it: .chug/tasks/applier-apart.sh and the catalog's
# `ci` and `ci-azure`, run by applier-apart.py. What it holds is in that
# file's header.
#
# `dash` because the catalog's commands run under /bin/sh, which is dash in
# the image a job runs in; git and gnutar, which the commands fetch and unpack
# main's copy with.
{ pkgs }:

pkgs.runCommand "chuggy-applier-apart" {
  nativeBuildInputs = [ pkgs.python3 pkgs.git pkgs.dash pkgs.gnutar ];
} ''
  set -eu
  python3 -I ${./applier-apart.py} ${../.} "$(mktemp -d)"
  touch "$out"
''
