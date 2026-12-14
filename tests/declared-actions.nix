# This repository's action declarations, `.chug/actions`, held to chuggy's
# rules, and each refusal proved over a case in tests/declared-actions/. The
# rules, and what the check cannot see, are declared-actions.py's header.
# Python and its standard library alone, so the same script runs in the image
# an evaluation runs in.
{ pkgs }:

pkgs.runCommand "chuggy-declared-actions" {
  nativeBuildInputs = [ pkgs.python3 ];
} ''
  set -eu
  python3 ${./declared-actions.py} ${../.chug/actions}
  python3 ${./declared-actions.py} --fixtures ${./declared-actions}
  touch "$out"
''
