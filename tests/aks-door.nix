# The door, cluster/aks/door/, rendered with every AKS layer by `kubectl
# kustomize` and then run: its rules in Ory Oathkeeper v26.2.0, the release
# the door's image carries, identity.chug.gy's Middlewares in the Traefik
# release cluster/aks/platform/ installs, its public set's template in helm, and its Job's
# script against a stand-in Hydra.
# What it holds, and why, is aks-door.py's header.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
  # nixpkgs carries 0.40; the door's rules are run by the release it serves.
  # The release's binary is linked statically.
  oathkeeper = pkgs.runCommand "oathkeeper-26.2.0" {
    src = pkgs.fetchurl {
      url = "https://github.com/ory/oathkeeper/releases/download/v26.2.0/oathkeeper_26.2.0-linux_64bit.tar.gz";
      sha256 = "03e4e5bd90f8b17767fa52d988cd6862732923198de9ecd9053e58648e7e8528";
    };
  } ''
    tar -xzf $src oathkeeper
    install -Dm755 oathkeeper $out/bin/oathkeeper
  '';
  # The check refuses a release other than the one the platform layer names.
  traefik = pkgs.runCommand "traefik-3.8.1" {
    src = pkgs.fetchurl {
      url = "https://github.com/traefik/traefik/releases/download/v3.8.1/traefik_v3.8.1_linux_amd64.tar.gz";
      sha256 = "555c207423f39f74acc204f5e791b64e953959c6b9394c62a144361a259fdc40";
    };
  } ''
    tar -xzf $src traefik
    install -Dm755 traefik $out/bin/traefik
  '';
in
pkgs.runCommand "chuggy-aks-door" {
  nativeBuildInputs = [ pkgs.kubectl python ];
} ''
  set -eu
  python3 ${./aks-door.py} ${../.} ${oathkeeper}/bin/oathkeeper \
    ${pkgs.kubernetes-helm}/bin/helm ${traefik}/bin/traefik "$PWD/work"
  touch "$out"
''
