variable "project_id" {
  type        = string
  description = "Existing Google Cloud project with billing enabled."
}
variable "region" {
  type    = string
  default = "asia-south1"
}
variable "zone" {
  type    = string
  default = "asia-south1-a"
}
variable "name" {
  type        = string
  default     = "tubeforge-dev"
  description = "Base name for shared firewall tags/budget and the CPU render VM."
}
variable "enable_cpu_vm" {
  type        = bool
  default     = true
  description = "Provision the CPU-only render VM (vm_cpu.tf). Set false to destroy/omit it."
}
variable "machine_type" {
  type    = string
  default = "n2-standard-8"
}
variable "boot_disk_gb" {
  type    = number
  default = 100
}
variable "enable_gpu_vm" {
  type        = bool
  default     = false
  description = "Provision the NVIDIA L4 GPU render/Wan VM (vm_gpu.tf)."
}
variable "gpu_name" {
  type        = string
  default     = "tubeforge-gpu"
  description = "Compute Engine instance name for the GPU VM."
}
variable "gpu_zone" {
  type        = string
  default     = ""
  description = "Optional zone override for the GPU VM (defaults to var.zone when empty; useful for L4 Spot availability across zones in the same region)."
}
variable "gpu_machine_type" {
  type        = string
  default     = "g2-standard-8"
  description = "GPU-capable machine type (g2-standard-8 includes 1x NVIDIA L4 24 GB)."
}
variable "gpu_boot_disk_gb" {
  type        = number
  default     = 200
  description = "Boot disk size in GB for the GPU VM (200 GB accommodates OS, TubeForge, and ~32 GB Wan 2.2 weights)."
}
variable "gpu_image" {
  type        = string
  default     = "deeplearning-platform-release/common-cu129-ubuntu-2404-nvidia-580"
  description = "Deep Learning VM image with CUDA and NVIDIA driver support."
}
variable "gpu_provisioning_model" {
  type        = string
  default     = "SPOT"
  description = "Provisioning model for the GPU VM: SPOT (~50% cheaper, preemptible) or STANDARD (on-demand)."
  validation {
    condition     = contains(["SPOT", "STANDARD"], var.gpu_provisioning_model)
    error_message = "gpu_provisioning_model must be either SPOT or STANDARD."
  }
}
variable "gpu_max_run_seconds" {
  type        = number
  default     = 14400
  description = "Hard auto-stop runtime cap in seconds for the GPU VM (14400 = 4 hours; 0 disables the cap)."
  validation {
    condition     = var.gpu_max_run_seconds == 0 || var.gpu_max_run_seconds >= 600
    error_message = "gpu_max_run_seconds must be 0 (disabled) or at least 600 seconds."
  }
}
variable "bucket_name" {
  type        = string
  description = "Globally unique GCS bucket name."
}
variable "service_account_id" {
  type    = string
  default = "tubeforge-dev-vm"
}
variable "network" {
  type        = string
  default     = "default"
  description = "Existing VPC network; default VPC must exist if left unchanged."
}
variable "external_ip" {
  type        = bool
  default     = true
  description = "Needed for outbound package downloads unless the VPC provides Cloud NAT. SSH remains restricted to IAP."
}
variable "billing_account_id" {
  type        = string
  default     = ""
  description = "Optional billing account ID, without billingAccounts/ prefix; enables project budget alerts."
}
variable "budget_amount" {
  type        = number
  default     = 28000
  description = "Alert budget, in billing-account currency; alerts are not spending limits."
}
variable "budget_currency" {
  type    = string
  default = "INR"
}
