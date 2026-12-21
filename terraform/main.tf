resource "google_bigquery_dataset" "pipeline" {
  project                    = local.project
  dataset_id                 = "cicd_pipeline_${var.environment}"
  location                   = "EU"
  delete_contents_on_destroy = false

  lifecycle {
    prevent_destroy = true

    precondition {
      condition     = terraform.workspace == var.environment
      error_message = "The selected workspace must match the environment variable file."
    }
  }
}
