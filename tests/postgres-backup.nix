# The Postgres backup on AKS and its restore, run as the rendered pods give
# them against a PostgreSQL and an `rclone serve s3` started inside the build.
# What is the render's and what is this suite's, and the cases, are in
# postgres-backup.py's header.
#
# `postgresql_17` because it is the newest major this nixpkgs pins; the pods
# run 18's clients.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
  # The rclone the pods' image ships, not this nixpkgs' 1.68, which reads
  # `--time-format unix`, as download.sh passes it, as a literal layout and
  # prints "unix". The build below refuses a pod whose rclone image is another
  # version. The hash is the zip's line in the release's SHA256SUMS.
  rcloneVersion = "1.76.1";
  rclone = pkgs.runCommand "rclone-${rcloneVersion}" {
    nativeBuildInputs = [ pkgs.unzip ];
    src = pkgs.fetchurl {
      url = "https://downloads.rclone.org/v${rcloneVersion}/rclone-v${rcloneVersion}-linux-amd64.zip";
      sha256 = "76e009a1d5d9325eeec3f9e0f6140c48f7b06a8cc66cec4d8ce8f1024ffa6c31";
    };
  } ''
    unzip -q $src
    install -Dm755 rclone-v${rcloneVersion}-linux-amd64/rclone $out/bin/rclone
  '';
in
pkgs.runCommand "chuggy-postgres-backup" {
  nativeBuildInputs = [
    pkgs.kubectl python pkgs.postgresql_17 pkgs.age rclone pkgs.bash pkgs.coreutils
  ];
} ''
  set -eu
  if grep -h 'image: rclone/' ${../cluster/aks/postgres-backup}/*.yaml |
      grep -v "image: rclone/rclone:${rcloneVersion}@"; then
    echo "a pod's rclone is not ${rcloneVersion}, the one this test runs" >&2
    exit 1
  fi
  mkdir work
  python3 ${./postgres-backup.py} ${../.} ${./aks-tofu-output.json} "$PWD/work" ||
    { cat work/pods/*/output.log work/server.log work/store.log >&2 || true; exit 1; }
  touch "$out"
''
