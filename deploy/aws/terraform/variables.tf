variable "region" {
  description = "AWS region. ap-south-1 = Asia Pacific (Mumbai)."
  type        = string
  default     = "ap-south-1"
}

variable "name_prefix" {
  description = "Prefix for all resource names (lower case, digits, dashes)."
  type        = string
  default     = "supermarket-twin"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,30}$", var.name_prefix))
    error_message = "name_prefix: 3-31 characters, lower case letters, digits and dashes, starting with a letter."
  }
}

variable "create_instance" {
  description = "Phase 1 = false (bucket, secret, logs only - then upload the app bundle and the stage zip). Phase 2 = true (GPU instance)."
  type        = bool
  default     = true
}

variable "instance_type" {
  description = "GPU instance type. g6e.2xlarge (1x NVIDIA L40S 48 GB, 8 vCPU, 64 GiB) is the type NVIDIA documents for Isaac Sim 5.0 on AWS. Cheaper, NOT validated: g6.2xlarge (1x L4)."
  type        = string
  default     = "g6e.2xlarge"
}

variable "availability_zone" {
  description = "Availability zone for the subnet + instance. Empty = first zone of the region that offers instance_type."
  type        = string
  default     = ""
}

variable "allowed_cidrs" {
  description = "IPv4 CIDRs allowed to open the dashboard (443/tcp) and receive the video (47998/udp), e.g. [\"203.0.113.10/32\"]. Required. 0.0.0.0/0 is possible (the password still protects the page) but not recommended."
  type        = list(string)

  validation {
    condition     = length(var.allowed_cidrs) > 0 && alltrue([for c in var.allowed_cidrs : can(cidrnetmask(c))])
    error_message = "allowed_cidrs must contain at least one valid IPv4 CIDR, e.g. 203.0.113.10/32."
  }
}

variable "domain_name" {
  description = "Optional DNS name for the dashboard (e.g. twin.example.com) pointing to the Elastic IP. Set = trusted Let's Encrypt certificate. Empty = self-signed certificate on https://<elastic-ip> (browser warning)."
  type        = string
  default     = ""
}

variable "route53_zone_id" {
  description = "Optional Route 53 hosted zone ID of domain_name. Set = Terraform creates the A record. Empty = create the DNS record yourself."
  type        = string
  default     = ""
}

variable "acme_email" {
  description = "Optional e-mail address for the Let's Encrypt account (expiry notices). Only used with domain_name."
  type        = string
  default     = ""
}

variable "acme_http_from_anywhere" {
  description = "Open 80/tcp to 0.0.0.0/0 so Let's Encrypt can validate domain_name (HTTP-01). Port 80 only serves the challenge + a redirect to HTTPS. Ignored without domain_name."
  type        = bool
  default     = true
}

variable "dashboard_user" {
  description = "User name for the dashboard password prompt (HTTP basic auth)."
  type        = string
  default     = "twin"
}

variable "dashboard_password" {
  description = "Optional dashboard password. Leave EMPTY (recommended) and set it with 'aws secretsmanager put-secret-value' (see runbook) so it never lands in the Terraform state."
  type        = string
  default     = ""
  sensitive   = true
}

variable "ngc_secret_enabled" {
  description = "Create a Secrets Manager secret for an NGC API key (docker login nvcr.io). Not needed today: nvcr.io/nvidia/isaac-sim:5.0.0 pulled anonymously when this was written."
  type        = bool
  default     = false
}

variable "root_volume_gb" {
  description = "Root EBS volume (gp3) size in GiB: OS, NVIDIA driver, Isaac Sim image (~7.6 GB compressed), stage, shader / extension caches."
  type        = number
  default     = 150
}

variable "ami_ssm_parameter" {
  description = "Public SSM parameter with the Ubuntu AMI ID (Canonical). The AMI is only read when the instance is created."
  type        = string
  default     = "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id"
}

variable "nvidia_driver_package" {
  description = "Ubuntu package of the NVIDIA driver installed on the host. R580 = the branch the twin is developed on (580.178.04) and validated by NVIDIA for Omniverse (580.95.05)."
  type        = string
  default     = "nvidia-driver-580-server"
}

variable "isaac_sim_image" {
  description = "Official Isaac Sim container, pinned by digest (tag 5.0.0, digest read from nvcr.io)."
  type        = string
  default     = "nvcr.io/nvidia/isaac-sim:5.0.0@sha256:499e1fd7a3ffc68c6c6fff466d4a6a6dc9ab1573e0a28dbd5f100501ea64e410"
}

variable "caddy_image" {
  description = "Caddy web server image (HTTPS, password, reverse proxy), pinned by digest."
  type        = string
  default     = "caddy:2.11.4@sha256:0c994536bddb66445885237f1a5dcc1916bccea922661c76b4e9fc24061f9b52"
}

variable "kit_extra_args" {
  description = "Extra Isaac Sim / Kit arguments, e.g. \"--/exts/hover.extension.python/stream_render_profile=default\"."
  type        = string
  default     = ""
}

variable "max_runtime_hours" {
  description = "The instance stops itself this many hours after each start (safety net against forgotten demos). 0 = off. Extend a running demo with 'twin-ctl.sh extend <hours>'."
  type        = number
  default     = 4
}

variable "nightly_stop_enabled" {
  description = "EventBridge Scheduler stops the instance every day at nightly_stop_cron (second safety net)."
  type        = bool
  default     = true
}

variable "nightly_stop_cron" {
  description = "When the nightly stop runs (EventBridge Scheduler cron, in nightly_stop_timezone)."
  type        = string
  default     = "cron(0 22 * * ? *)"
}

variable "nightly_stop_timezone" {
  description = "Time zone of nightly_stop_cron."
  type        = string
  default     = "Asia/Kolkata"
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention for the Isaac Sim + web server logs."
  type        = number
  default     = 30
}

variable "backup_noncurrent_days" {
  description = "Old versions of backed-up data/ files are kept this many days."
  type        = number
  default     = 90
}

variable "budget_monthly_usd" {
  description = "Optional monthly AWS budget (USD) with e-mail alerts at 80 % actual / 100 % forecast. 0 = no budget."
  type        = number
  default     = 0
}

variable "budget_email" {
  description = "E-mail address for the budget alerts (needed when budget_monthly_usd > 0)."
  type        = string
  default     = ""
}

variable "ssh_key_name" {
  description = "Optional EC2 key pair for SSH. Empty (recommended) = no SSH; use SSM Session Manager."
  type        = string
  default     = ""
}

variable "ssh_cidrs" {
  description = "CIDRs allowed to SSH (22/tcp). Only used with ssh_key_name."
  type        = list(string)
  default     = []
}

variable "vpc_cidr" {
  description = "CIDR of the dedicated VPC."
  type        = string
  default     = "10.42.0.0/16"
}
