# The Azure environment under infra/azure, the Cloudflare tokens under
# infra/cloudflare, and the trust in job identities under infra/job-identity: that their Terraform is formatted, that each takes one
# version of each provider and has a CLI ceiling (terraform-pins.py), that
# each Cloudflare provider has a reader that only reads, and that no token
# there may write tokens (cloudflare-readers.py), that none of them reads a
# Cloudflare token's value or makes a password that its state would hold, and
# that the Log Analytics workspace refuses its shared keys
# (terraform-state-values.py), that the audit log's filter drops only what it
# names (audit-transform.py), and that its cluster gives
# pods and services the ranges k3s gives them. The NetworkPolicies under
# cluster/ name both ranges, and the k3s module's clusterCidr defaults to the
# first, so a cluster on either addresses pods where the policies expect them.
{ pkgs }:

pkgs.runCommand "chuggy-azure-infra" {
  nativeBuildInputs = [ pkgs.opentofu pkgs.gnugrep pkgs.python3 ];
} ''
  set -eu
  root=${../.}
  tofu fmt -check -recursive -diff "$root/infra/azure"
  tofu fmt -check -recursive -diff "$root/infra/cloudflare"
  tofu fmt -check -recursive -diff "$root/infra/job-identity"
  python3 -I ${./terraform-pins.py} "$root"
  python3 -I ${./cloudflare-readers.py} "$root"
  python3 -I ${./terraform-state-values.py} "$root"
  python3 -I ${./audit-transform.py} "$root"
  grep -Eq '^\s*pod_cidr\s*=\s*"10\.42\.0\.0/16"$' "$root/infra/azure/aks.tf"
  grep -Eq '^\s*service_cidr\s*=\s*"10\.43\.0\.0/16"$' "$root/infra/azure/aks.tf"
  grep -Fq 'default = "10.42.0.0/16";' "$root/modules/k3s-server.nix"
  touch "$out"
''
