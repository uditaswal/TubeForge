# GPU render & Wan 2.2 VM profile (enabled when enable_gpu_vm = true).
# Uses the same IAP-only SSH firewall tag and bucket-scoped VM service account.
resource "google_compute_instance" "gpu" {
  count        = var.enable_gpu_vm ? 1 : 0
  name         = var.gpu_name
  machine_type = var.gpu_machine_type
  zone         = var.gpu_zone != "" ? var.gpu_zone : var.zone
  tags         = ["${var.name}-iap-ssh"]

  boot_disk {
    initialize_params {
      image = var.gpu_image
      size  = var.gpu_boot_disk_gb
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

  scheduling {
    provisioning_model          = var.gpu_provisioning_model
    preemptible                 = var.gpu_provisioning_model == "SPOT"
    automatic_restart           = false
    on_host_maintenance         = "TERMINATE"
    instance_termination_action = var.gpu_provisioning_model == "SPOT" || var.gpu_max_run_seconds > 0 ? "STOP" : null

    dynamic "max_run_duration" {
      for_each = var.gpu_max_run_seconds > 0 ? [var.gpu_max_run_seconds] : []
      content {
        seconds = max_run_duration.value
      }
    }
  }

  metadata = {
    enable-oslogin         = "TRUE"
    block-project-ssh-keys = "TRUE"
    install-nvidia-driver  = "True"
  }
  metadata_startup_script = file("${path.module}/startup-gpu.sh")

  service_account {
    email  = google_service_account.vm.email
    scopes = ["https://www.googleapis.com/auth/cloud-platform"]
  }
  depends_on = [google_project_service.api]
}
