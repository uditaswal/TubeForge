# CPU-only render VM profile (enabled when enable_cpu_vm = true).
# Preserves state address when upgrading from single-instance main.tf.
moved {
  from = google_compute_instance.dev
  to   = google_compute_instance.dev[0]
}

resource "google_compute_instance" "dev" {
  count        = var.enable_cpu_vm ? 1 : 0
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
