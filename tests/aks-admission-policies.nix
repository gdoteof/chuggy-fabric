# Every admission policy and binding the AKS layers render, created in a
# kube-apiserver of the cluster's minor version over an etcd, both started
# inside the build. What it holds, and why, is aks-admission-policies.py's
# header.
#
# The release's kube-apiserver and not this nixpkgs' kubernetes, which is
# 1.31: the CEL a policy may use grows with the server. The hash is the
# release's kube-apiserver.sha256; the version is the cluster's
# (infra/azure/environments/production.tfvars), which the script holds it to.
{ pkgs }:

let
  python = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);
  version = "1.36.6";
  kube-apiserver = pkgs.runCommand "kube-apiserver-${version}" {
    src = pkgs.fetchurl {
      url = "https://dl.k8s.io/release/v${version}/bin/linux/amd64/kube-apiserver";
      sha256 = "88619f24329ace76d9c2f7c2fbdd5a8a28831e711df403d7aaca93ece51254fb";
    };
  } ''
    install -Dm755 $src $out/bin/kube-apiserver
  '';
in
pkgs.runCommand "chuggy-aks-admission-policies" {
  nativeBuildInputs = [ pkgs.kubectl python kube-apiserver pkgs.etcd pkgs.openssl ];
} ''
  set -eu
  mkdir work
  python3 ${./aks-admission-policies.py} ${../.} ${./aks-tofu-output.json} "$PWD/work" ||
    { tail -n 50 work/kube-apiserver.log >&2 || true; exit 1; }
  touch "$out"
''
