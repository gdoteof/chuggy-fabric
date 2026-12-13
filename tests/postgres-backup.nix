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
  # prints "unix". postgres-backup.py refuses a rendered rclone container
  # tagged with another release. The hash is the zip's line in the release's
  # SHA256SUMS.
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
  # Azure's server has two extensions of its own in `postgres`, `azure` and
  # `pgaadauth`, which a PostgreSQL elsewhere does not. The source server here
  # has extensions of those names, each making one function, and a third,
  # `not_azure`; the restore's scratch server is the plain one on PATH, which
  # has none of them.
  azureExtensions = pkgs.runCommand "azure-extensions-stand-in" { } ''
    dir=$out/share/postgresql/extension
    mkdir -p "$dir"
    for name in azure pgaadauth not_azure; do
      printf '%s\n' "comment = 'a stand-in extension, $name'" "default_version = '1.0'" \
        "schema = pg_catalog" "relocatable = false" >"$dir/$name.control"
      echo "CREATE FUNCTION pg_catalog.''${name}_stand_in() RETURNS int LANGUAGE sql AS 'SELECT 1';" \
        >"$dir/$name--1.0.sql"
    done
  '';
  source = pkgs.postgresql_17.withPackages (_: [ azureExtensions ]);
in
pkgs.runCommand "chuggy-postgres-backup" {
  nativeBuildInputs = [
    pkgs.kubectl python pkgs.postgresql_17 pkgs.age rclone pkgs.bash pkgs.coreutils
  ];
} ''
  set -eu
  mkdir work
  SOURCE_POSTGRES=${source}/bin \
    python3 ${./postgres-backup.py} ${../.} ${./aks-tofu-output.json} "$PWD/work" ||
    { cat work/pods/*/output.log work/server.log work/store.log >&2 || true; exit 1; }
  touch "$out"
''
