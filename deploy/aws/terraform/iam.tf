# ------------------------------------------------------------------ instance role (least privilege)
data "aws_iam_policy_document" "ec2_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "twin" {
  name               = "${var.name_prefix}-instance"
  assume_role_policy = data.aws_iam_policy_document.ec2_assume.json
}

# SSM Session Manager (shell without SSH) + Run Command (twin-ctl.sh status / extend / restart).
resource "aws_iam_role_policy_attachment" "ssm_core" {
  role       = aws_iam_role.twin.name
  policy_arn = "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

data "aws_iam_policy_document" "twin" {
  statement {
    sid       = "ListOwnPrefixes"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.twin.arn]
    condition {
      test     = "StringLike"
      variable = "s3:prefix"
      values   = ["deploy/*", "artifacts/*", "backups/*"]
    }
  }

  statement {
    sid     = "ReadDeployAndArtifacts"
    actions = ["s3:GetObject"]
    resources = [
      "${aws_s3_bucket.twin.arn}/deploy/*",
      "${aws_s3_bucket.twin.arn}/artifacts/*",
      "${aws_s3_bucket.twin.arn}/backups/*",
    ]
  }

  statement {
    sid       = "WriteBackups"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.twin.arn}/backups/*"]
  }

  statement {
    sid     = "ReadSecrets"
    actions = ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"]
    resources = concat(
      [aws_secretsmanager_secret.dashboard.arn],
      [for s in aws_secretsmanager_secret.ngc : s.arn],
    )
  }

  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
    resources = ["${aws_cloudwatch_log_group.twin.arn}:*"]
  }
}

resource "aws_iam_role_policy" "twin" {
  name   = "${var.name_prefix}-instance"
  role   = aws_iam_role.twin.id
  policy = data.aws_iam_policy_document.twin.json
}

resource "aws_iam_instance_profile" "twin" {
  name = "${var.name_prefix}-instance"
  role = aws_iam_role.twin.name
}
