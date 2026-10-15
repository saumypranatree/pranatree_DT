# ------------------------------------------------------------------ S3: scripts, artifacts, backups
#   deploy/instance/*        instance scripts + docker compose (uploaded by Terraform from ../instance)
#   deploy/config/twin.env   instance configuration (rendered by Terraform)
#   artifacts/               app bundle + stage zip (uploaded by the owner with twin-ctl.sh)
#   backups/data/            data/ files written by the running twin (versioned)
resource "random_id" "bucket" {
  byte_length = 4
}

resource "aws_s3_bucket" "twin" {
  bucket        = "${var.name_prefix}-${data.aws_caller_identity.current.account_id}-${random_id.bucket.hex}"
  force_destroy = false
}

resource "aws_s3_bucket_public_access_block" "twin" {
  bucket                  = aws_s3_bucket.twin.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "twin" {
  bucket = aws_s3_bucket.twin.id
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "twin" {
  bucket = aws_s3_bucket.twin.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "twin" {
  bucket = aws_s3_bucket.twin.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "twin" {
  bucket = aws_s3_bucket.twin.id

  rule {
    id     = "expire-old-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = var.backup_noncurrent_days
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  depends_on = [aws_s3_bucket_versioning.twin]
}

data "aws_iam_policy_document" "bucket" {
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.twin.arn, "${aws_s3_bucket.twin.arn}/*"]
    principals {
      type        = "*"
      identifiers = ["*"]
    }
    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "twin" {
  bucket     = aws_s3_bucket.twin.id
  policy     = data.aws_iam_policy_document.bucket.json
  depends_on = [aws_s3_bucket_public_access_block.twin]
}

locals {
  instance_dir   = "${path.module}/../instance"
  instance_files = fileset(local.instance_dir, "**")
  app_bundle_key = "artifacts/twin-app.tar.gz"
  stage_zip_key  = "artifacts/supermarket_stage.zip"
}

resource "aws_s3_object" "instance_files" {
  for_each = local.instance_files

  bucket = aws_s3_bucket.twin.id
  key    = "deploy/instance/${each.value}"
  source = "${local.instance_dir}/${each.value}"
  etag   = filemd5("${local.instance_dir}/${each.value}")
}

# Instance configuration. Read by the instance at every start (twin-prepare.sh), so 'terraform apply' +
# 'twin-ctl.sh restart' applies changes without replacing the instance. No secrets in here.
resource "aws_s3_object" "config" {
  bucket       = aws_s3_bucket.twin.id
  key          = "deploy/config/twin.env"
  content_type = "text/plain"
  content = templatefile("${path.module}/twin.env.tftpl", {
    region                = var.region
    bucket                = aws_s3_bucket.twin.bucket
    name_prefix           = var.name_prefix
    log_group             = aws_cloudwatch_log_group.twin.name
    password_secret_id    = aws_secretsmanager_secret.dashboard.arn
    ngc_secret_id         = var.ngc_secret_enabled ? aws_secretsmanager_secret.ngc[0].arn : ""
    dashboard_user        = var.dashboard_user
    domain_name           = var.domain_name
    acme_email            = var.acme_email
    isaac_sim_image       = var.isaac_sim_image
    caddy_image           = var.caddy_image
    nvidia_driver_package = var.nvidia_driver_package
    kit_extra_args        = var.kit_extra_args
    max_runtime_hours     = var.max_runtime_hours
    app_bundle_key        = local.app_bundle_key
    stage_zip_key         = local.stage_zip_key
  })
}

# ------------------------------------------------------------------ secrets
resource "aws_secretsmanager_secret" "dashboard" {
  name                    = "${var.name_prefix}/dashboard-password"
  description             = "Dashboard password (plain text; the instance turns it into a bcrypt hash for Caddy)."
  recovery_window_in_days = 7
}

# Only when the password is given as a Terraform variable (it is then also stored in the Terraform state).
resource "aws_secretsmanager_secret_version" "dashboard" {
  count         = var.dashboard_password != "" ? 1 : 0
  secret_id     = aws_secretsmanager_secret.dashboard.id
  secret_string = var.dashboard_password
}

resource "aws_secretsmanager_secret" "ngc" {
  count                   = var.ngc_secret_enabled ? 1 : 0
  name                    = "${var.name_prefix}/ngc-api-key"
  description             = "Optional NGC API key for docker login nvcr.io (user \"$oauthtoken\")."
  recovery_window_in_days = 7
}

# ------------------------------------------------------------------ logs
resource "aws_cloudwatch_log_group" "twin" {
  name              = "/${var.name_prefix}/twin"
  retention_in_days = var.log_retention_days
}
