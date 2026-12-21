locals {
  # Match the 60-day BigQuery Sandbox defaults for tables and partitions.
  sandbox_expiration_ms = 60 * 24 * 60 * 60 * 1000
}

resource "google_bigquery_dataset" "pipeline" {
  project                    = local.project
  dataset_id                 = "cicd_pipeline_${var.environment}"
  location                   = "EU"
  delete_contents_on_destroy = false

  default_table_expiration_ms     = local.sandbox_expiration_ms
  default_partition_expiration_ms = local.sandbox_expiration_ms

  lifecycle {
    prevent_destroy = true

    precondition {
      condition     = terraform.workspace == var.environment
      error_message = "The selected workspace must match the environment variable file."
    }
  }
}
