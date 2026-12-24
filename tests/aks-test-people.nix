# The four test people at Kratos, cluster/aks/ory/test-people.*, rendered with
# every AKS layer by `kubectl kustomize`, and their script run against Kratos
# v26.2.0 and a stand-in API server. What it holds, and why, is
# aks-test-people.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
  # nixpkgs carries no Kratos of this release. The release's musl build is byte
  # for byte the /usr/bin/kratos of the linux/amd64 image that
  # cluster/apps/ory-kratos.yaml pins, and is linked to musl's libc alone, whose
  # loader the wrapper names.
  kratos = pkgs.runCommand "kratos-26.2.0" {
    src = pkgs.fetchurl {
      url = "https://github.com/ory/kratos/releases/download/v26.2.0/kratos_26.2.0-linux_sqlite_libmusl_64bit.tar.gz";
      sha256 = "8678ea605a40e163941ae0f0ead54abd3057c7c4a04499a79ac7f0c52b402b95";
    };
  } ''
    tar -xzf $src kratos
    install -Dm755 kratos $out/libexec/kratos
    mkdir $out/bin
    printf '#!%s\nexec %s %s "$@"\n' ${pkgs.runtimeShell} \
      ${pkgs.musl}/lib/ld-musl-x86_64.so.1 $out/libexec/kratos > $out/bin/kratos
    chmod +x $out/bin/kratos
  '';
in
pkgs.runCommand "chuggy-aks-test-people" {
  nativeBuildInputs = [ pkgs.kubectl python pkgs.openssl ];
  # libcrypt.so.1, which Debian's python image carries, with `$2a$` in it.
  LD_LIBRARY_PATH = "${pkgs.libxcrypt-legacy}/lib";
} ''
  set -eu
  python3 ${./aks-test-people.py} ${../.} ${kratos}/bin/kratos
  touch "$out"
''
