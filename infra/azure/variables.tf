variable "environment" {
  description = "The environment's name, which every resource's name carries: production, or later staging."
  type        = string
}

variable "location" {
  description = "The Azure region, which must offer every zone in zones."
  type        = string
}

variable "zones" {
  description = "The availability zones the core node pool spreads over."
  type        = list(string)
  default     = ["1", "2", "3"]
}

variable "address_space" {
  description = "The virtual network's range, a /16. It must not overlap the cluster's pod and service ranges (aks.tf), the WireGuard mesh (10.100.0.0/24, 10.101.0.0/24) or 10.0.0.0/16."
  type        = string
}

variable "kubernetes_version" {
  description = "The Kubernetes minor version. AKS applies patch releases within it on its own."
  type        = string
}

variable "core_vm_size" {
  description = "The size of the core pool's nodes."
  type        = string
}

variable "core_min_count" {
  description = "The fewest nodes the core pool scales down to."
  type        = number
}

variable "core_max_count" {
  description = "The most nodes the core pool scales up to."
  type        = number
}
