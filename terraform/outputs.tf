output "dataset_id" {
  description = "BigQuery dataset for the selected environment."
  value       = google_bigquery_dataset.pipeline.dataset_id
}
