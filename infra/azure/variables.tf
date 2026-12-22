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

variable "builder_arm64_vm_size" {
  description = "The size of the Arm build pool's nodes, which build the linux/arm64 half of every image."
  type        = string
}

variable "builder_arm64_zones" {
  description = "The availability zones the Arm build pool may place nodes in."
  type        = list(string)
  default     = ["1", "2", "3"]
}

variable "builder_amd64_vm_size" {
  description = "The size of the x86 build pool's nodes, which build the linux/amd64 half of every image."
  type        = string
}

variable "builder_amd64_zones" {
  description = "The availability zones the x86 build pool may place nodes in. Empty places them in the region without choosing a zone."
  type        = list(string)
  default     = []
}

variable "builder_max_count" {
  description = "The most nodes each build pool scales up to. Both scale down to none when nothing is building."
  type        = number
}

variable "worker_amd64_vm_size" {
  description = "The size of the x86 pool hosted workers run on."
  type        = string
}

variable "worker_amd64_zones" {
  description = "The availability zones the hosted workers' pool may place nodes in. Empty places them in the region without choosing a zone."
  type        = list(string)
  default     = []
}

variable "worker_max_count" {
  description = "The most nodes the hosted workers' pool scales up to. It scales down to none when no worker runs."
  type        = number
}

variable "spend_check_dip_alert" {
  description = "Whether the milestone's dip alert is on. Off until a run first reports every watched category at $1.50 or more: before the platform runs whole every day is a dip, and the milestone's 60-day run cannot start."
  type        = bool
  default     = false
}

variable "drift_missing_alert" {
  description = "Whether the alert on a silent drift check is on. Off until both nightly checks, infra/azure's and infra/cloudflare's, have sent a record: before then every night is a silent one."
  type        = bool
  default     = false
}

variable "log_retention_days" {
  description = "How many days the Log Analytics workspace keeps what it collects."
  type        = number
  default     = 30
}

variable "log_daily_quota_gb" {
  description = "The most the Log Analytics workspace takes in a day, in GB, before it stops until the workspace's daily reset."
  type        = number
  default     = 5
}

variable "postgres_version" {
  description = "The Postgres major version. It matches the server the data comes from, so moving is a dump and restore."
  type        = string
}

variable "postgres_sku" {
  description = "The Postgres server's compute size. Only the General Purpose and Memory Optimized tiers can take a standby."
  type        = string
}

variable "postgres_storage_mb" {
  description = "The Postgres server's storage, in MiB. It grows on its own when nearly full and never shrinks."
  type        = number
}

variable "postgres_zone" {
  description = "The availability zone the Postgres primary runs in."
  type        = string
  default     = "1"
}

variable "postgres_standby_zone" {
  description = "The zone a standby runs in, which turns on high availability with it. Null runs no standby."
  type        = string
  default     = null

  validation {
    condition     = var.postgres_standby_zone == null || !startswith(var.postgres_sku, "B_")
    error_message = "A standby needs a General Purpose or Memory Optimized postgres_sku. Move off Burstable first, in an apply of its own that restarts the server, then set the standby."
  }
}

variable "postgres_backup_retention_days" {
  description = "How many days of point-in-time restore the Postgres server keeps."
  type        = number
  default     = 14
}
