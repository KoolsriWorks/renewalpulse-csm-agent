terraform {
  required_version = ">= 1.5"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

resource "google_service_account" "runner" {
  account_id   = "renewalpulse-runner"
  display_name = "RenewalPulse job runtime"
}

resource "google_project_iam_custom_role" "predict" {
  role_id     = "renewalpulsePredict"
  title       = "RenewalPulse inference"
  permissions = ["aiplatform.endpoints.predict"]
}

resource "google_project_iam_member" "runner" {
  project = var.project_id
  role    = google_project_iam_custom_role.predict.name
  member  = "serviceAccount:${google_service_account.runner.email}"
}

# Provision only. A separate, authorized operator chooses when to execute the job.
resource "google_cloud_run_v2_job" "review" {
  name                = "renewalpulse"
  location            = var.region
  deletion_protection = false
  depends_on          = [google_project_iam_member.runner]

  template {
    template {
      service_account = google_service_account.runner.email
      max_retries     = 0
      timeout         = "600s"

      containers {
        image   = var.image
        command = ["python", "main.py"]
        args    = ["--db", "/tmp/reviews.sqlite", "--account", "Northwind Retail", "--mode", "vertex"]

        dynamic "env" {
          for_each = {
            GOOGLE_CLOUD_PROJECT  = var.project_id
            GOOGLE_CLOUD_LOCATION = var.location
            FAST_MODEL            = var.fast_model
            PLAN_MODEL            = var.plan_model
          }
          content {
            name  = env.key
            value = env.value
          }
        }
      }
    }
  }
}
