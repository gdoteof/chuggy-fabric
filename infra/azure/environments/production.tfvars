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
