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
  type    = string
  default = "tubeforge-dev"
}
variable "machine_type" {
  type    = string
  default = "n2-standard-8"
}
variable "boot_disk_gb" {
  type    = number
  default = 100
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
