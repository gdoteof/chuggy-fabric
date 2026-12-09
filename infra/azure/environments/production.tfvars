environment        = "production"
location           = "westus2"
address_space      = "10.60.0.0/16"
kubernetes_version = "1.36"

# Ampere Altra (Arm), the cheapest Arm size this subscription may place in
# all three zones: it may not use Cobalt 100 in West US 2. Two nodes while
# the cluster carries no traffic; the autoscaler adds them as work arrives.
core_vm_size   = "Standard_D4ps_v5"
core_min_count = 2
core_max_count = 6
