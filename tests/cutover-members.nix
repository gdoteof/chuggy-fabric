# The script members run to move their runners and chat hosts to chug.gy
# (cutover/members/), against a home cutover-members.py makes and stand-ins
# for systemctl, launchctl and the runner's CLI: what it holds is that file's
# header.
{ pkgs }:

pkgs.runCommand "chuggy-cutover-members" {
  nativeBuildInputs = [ pkgs.python3 pkgs.nodejs ];
} ''
  set -eu
  python3 ${./cutover-members.py} ${pkgs.nodejs}/bin/node ${../cutover/members/switch-to-chug-gy.mjs} "$PWD/work"
  touch "$out"
''
