terraform {
  required_version = ">= 1.5.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 5.0, < 8.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
  zone    = var.zone
}

locals {
  apis = toset([
    "compute.googleapis.com",
    "iam.googleapis.com",
    "iap.googleapis.com",
    "storage.googleapis.com",
    "texttospeech.googleapis.com",
  ])
}

resource "google_project_service" "api" {
  for_each           = local.apis
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

resource "google_service_account" "vm" {
  account_id   = var.service_account_id
  display_name = "TubeForge development VM"
  depends_on   = [google_project_service.api]
}

resource "google_storage_bucket" "artifacts" {
  name                        = var.bucket_name
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = false
  depends_on                  = [google_project_service.api]
}

resource "google_storage_bucket_iam_member" "vm_objects" {
  bucket = google_storage_bucket.artifacts.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.vm.email}"
}

resource "google_compute_firewall" "iap_ssh" {
  name          = "${var.name}-allow-iap-ssh"
  network       = var.network
  direction     = "INGRESS"
  source_ranges = ["35.235.240.0/20"]
  target_tags   = ["${var.name}-iap-ssh"]
  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
  depends_on = [google_project_service.api]
}

resource "google_compute_instance" "dev" {
  name         = var.name
  machine_type = var.machine_type
  zone         = var.zone
  tags         = ["${var.name}-iap-ssh"]

  boot_disk {
    initialize_params {
      image = "debian-cloud/debian-13"
      size  = var.boot_disk_gb
      type  = "pd-balanced"
    }
  }

  network_interface {
    network = var.network
    dynamic "access_config" {
      for_each = var.external_ip ? [1] : []
      content {}
    }
  }

  metadata = {
    enable-oslogin         = "TRUE"
    block-project-ssh-keys = "TRUE"
  }
  metadata_startup_script = file("${path.module}/startup.sh")

  service_account {
    email  = google_service_account.vm.email
    scopes = ["https://www.googleapis.com/auth/cloud-platform"]
  }
  depends_on = [google_project_service.api]
}

output "instance_name" { value = google_compute_instance.dev.name }
output "zone" { value = var.zone }
output "bucket" { value = google_storage_bucket.artifacts.name }
output "service_account" { value = google_service_account.vm.email }

# Deny other SSH sources even when the default VPC has a broad SSH allow rule.
# A higher-priority pre-existing VPC rule can still override these rules.
resource "google_compute_firewall" "deny_other_ssh" {
  name          = "${var.name}-deny-other-ssh"
  network       = var.network
  direction     = "INGRESS"
  priority      = 1100
  source_ranges = ["0.0.0.0/0"]
  target_tags   = ["${var.name}-iap-ssh"]
  deny {
    protocol = "tcp"
    ports    = ["22"]
  }
  depends_on = [google_project_service.api]
}

resource "google_project_service" "billing_budgets" {
  count              = var.billing_account_id == "" ? 0 : 1
  project            = var.project_id
  service            = "billingbudgets.googleapis.com"
  disable_on_destroy = false
}

data "google_project" "selected" {
  project_id = var.project_id
}

resource "google_billing_budget" "alerts" {
  count           = var.billing_account_id == "" ? 0 : 1
  billing_account = var.billing_account_id
  display_name    = "${var.name} project budget"
  budget_filter {
    projects = ["projects/${data.google_project.selected.number}"]
  }
  amount {
    specified_amount {
      currency_code = var.budget_currency
      units         = tostring(var.budget_amount)
    }
  }
  threshold_rules { threshold_percent = 0.5 }
  threshold_rules { threshold_percent = 0.8 }
  threshold_rules { threshold_percent = 1.0 }
  depends_on = [google_project_service.billing_budgets]
}

# The default VPC permits RDP from the internet. This Linux VM uses IAP/SSH only.
resource "google_compute_firewall" "deny_public_rdp" {
  name          = "${var.name}-deny-public-rdp"
  network       = var.network
  direction     = "INGRESS"
  priority      = 1100
  source_ranges = ["0.0.0.0/0"]
  target_tags   = ["${var.name}-iap-ssh"]
  deny {
    protocol = "tcp"
    ports    = ["3389"]
  }
  depends_on = [google_project_service.api]
}
