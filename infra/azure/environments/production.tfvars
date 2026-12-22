environment        = "production"
location           = "centralus"
address_space      = "10.60.0.0/16"
kubernetes_version = "1.36"

# Cobalt 200 (Arm), the one Arm family this subscription may place in all
# three zones in Central US. Two cores and 8GiB, of which AKS leaves 1.9 cores
# and 5.6GiB allocatable to pods; the services and monitoring that move here
# from k3s peaked near 8GiB together and used under a core. The autoscaler
# adds a node whenever their requests no longer fit.
core_vm_size   = "Standard_D2ps_v7"
core_min_count = 2
core_max_count = 6

# Build pools, scaled to none between builds, both in every zone: Arm on
# Cobalt 200, x86 on AMD.
builder_arm64_vm_size = "Standard_D4ps_v7"
builder_amd64_vm_size = "Standard_D4as_v7"
builder_amd64_zones   = ["1", "2", "3"]
builder_max_count     = 3

# Hosted workers, on AMD in every zone, scaled to none between runs. The
# disk each asks for puts about four on a node. Each may use four cores and
# 4GiB, and its Postgres sidecar more memory beside, so eight cores and 32GiB
# hold four at once without one starving the others of memory.
worker_amd64_vm_size = "Standard_D8as_v7"
worker_amd64_zones   = ["1", "2", "3"]
worker_max_count     = 3

# gtr runs Postgres 18.3, so the move is a dump and restore. General
# Purpose, two cores and 8GiB: chuggy's steady load is above what a Burstable
# B2s sustains without credits. It runs without a standby until signup opens,
# when postgres_standby_zone gives it a zone-redundant one. 32GiB is the least
# storage the service offers.
postgres_version    = "18"
postgres_sku        = "GP_Standard_D2ds_v5"
postgres_storage_mb = 32768
postgres_zone       = "1"

# Both drift checks have sent a record, so a check silent for a day is one
# that failed (README.md, "Drift").
drift_missing_alert = true
