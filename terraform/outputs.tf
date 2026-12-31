output "job_name" {
  value = google_cloud_run_v2_job.review.name
}

output "runtime_service_account" {
  value = google_service_account.runner.email
}
