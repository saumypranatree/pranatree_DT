# ------------------------------------------------------------------ nightly stop (safety net)
data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [data.aws_caller_identity.current.account_id]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  count              = var.create_instance && var.nightly_stop_enabled ? 1 : 0
  name               = "${var.name_prefix}-nightly-stop"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
}

resource "aws_iam_role_policy" "scheduler" {
  count = var.create_instance && var.nightly_stop_enabled ? 1 : 0
  name  = "stop-twin-instance"
  role  = aws_iam_role.scheduler[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["ec2:StopInstances"]
      Resource = aws_instance.twin[0].arn
    }]
  })
}

resource "aws_scheduler_schedule" "nightly_stop" {
  count                        = var.create_instance && var.nightly_stop_enabled ? 1 : 0
  name                         = "${var.name_prefix}-nightly-stop"
  schedule_expression          = var.nightly_stop_cron
  schedule_expression_timezone = var.nightly_stop_timezone

  flexible_time_window {
    mode = "OFF"
  }

  target {
    # EventBridge Scheduler universal target: arn:aws:scheduler:::aws-sdk:<service>:<apiAction>
    arn      = "arn:aws:scheduler:::aws-sdk:ec2:stopInstances"
    role_arn = aws_iam_role.scheduler[0].arn
    input    = jsonencode({ InstanceIds = [aws_instance.twin[0].id] })
  }
}

# ------------------------------------------------------------------ optional budget alert
resource "aws_budgets_budget" "monthly" {
  count        = var.budget_monthly_usd > 0 ? 1 : 0
  name         = "${var.name_prefix}-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_monthly_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  # Counts only resources tagged Project=<name_prefix>. The "Project" cost allocation tag must be activated
  # once in Billing > Cost allocation tags, otherwise the budget stays at 0.
  cost_filter {
    name   = "TagKeyValue"
    values = [format("user:Project$%s", var.name_prefix)]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_email]
  }

  lifecycle {
    precondition {
      condition     = var.budget_email != ""
      error_message = "budget_email is required when budget_monthly_usd > 0."
    }
  }
}
