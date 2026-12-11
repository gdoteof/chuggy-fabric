environment        = "production"
location           = "westus2"
address_space      = "10.60.0.0/16"
kubernetes_version = "1.36"

# Ampere Altra (Arm), the cheapest Arm size this subscription may place in
# all three zones: it may not use Cobalt 100 in West US 2. Two cores and
# 8GiB, about 4.9GiB and 1.3 cores of it left for pods once AKS has taken
# its share; the services and monitoring that move here from k3s peaked
# near 8GiB together and used under a core. The autoscaler adds a node
# whenever their requests no longer fit.
core_vm_size   = "Standard_D2ps_v5"
core_min_count = 2
core_max_count = 6

# Build pools, scaled to none between builds. Arm on Ampere in every zone;
# x86 on AMD, which this subscription may place in the region but in no zone.
builder_arm64_vm_size = "Standard_D4ps_v5"
builder_amd64_vm_size = "Standard_D4as_v5"
builder_amd64_zones   = []
builder_max_count     = 3

# gtr runs Postgres 18.3, so the move is a dump and restore. Two cores and
# 8GiB: over two weeks gtr's Postgres peaked at 0.9GiB and 0.4 cores. General
# Purpose, not Burstable, so it can take a zone-redundant standby once
# Microsoft allows it here and before signup opens.
postgres_version    = "18"
postgres_sku        = "GP_Standard_D2ds_v5"
postgres_storage_mb = 32768
postgres_zone       = "1"
