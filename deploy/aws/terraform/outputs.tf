output "region" {
  value = var.region
}

output "bucket" {
  description = "S3 bucket: scripts, artifacts (app bundle + stage zip), backups."
  value       = aws_s3_bucket.twin.bucket
}

output "app_bundle_s3_uri" {
  value = "s3://${aws_s3_bucket.twin.bucket}/${local.app_bundle_key}"
}

output "stage_zip_s3_uri" {
  value = "s3://${aws_s3_bucket.twin.bucket}/${local.stage_zip_key}"
}

output "password_secret_id" {
  description = "Secrets Manager secret holding the dashboard password."
  value       = aws_secretsmanager_secret.dashboard.name
}

output "ngc_secret_id" {
  value = var.ngc_secret_enabled ? aws_secretsmanager_secret.ngc[0].name : ""
}

output "log_group" {
  value = aws_cloudwatch_log_group.twin.name
}

output "availability_zone" {
  value = local.az
}

output "instance_id" {
  value = var.create_instance ? aws_instance.twin[0].id : ""
}

output "public_ip" {
  description = "Elastic IP of the twin (stays the same across stop / start)."
  value       = var.create_instance ? aws_eip.twin[0].public_ip : ""
}

output "dashboard_url" {
  value = var.create_instance ? (var.domain_name != "" ? "https://${var.domain_name}/" : "https://${aws_eip.twin[0].public_ip}/") : ""
}
