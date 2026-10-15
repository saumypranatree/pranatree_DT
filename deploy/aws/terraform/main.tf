data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

locals {
  instance_count = var.create_instance ? 1 : 0
  use_domain     = var.domain_name != ""

  # First AZ (sorted) that offers the instance type, unless one is given. An offering is not a capacity
  # guarantee: if a start fails with InsufficientInstanceCapacity, try again later or set availability_zone.
  offered_azs = sort(data.aws_ec2_instance_type_offerings.gpu.locations)
  az          = var.availability_zone != "" ? var.availability_zone : local.offered_azs[0]

  http_cidrs = local.use_domain && var.acme_http_from_anywhere ? ["0.0.0.0/0"] : var.allowed_cidrs
}

data "aws_ec2_instance_type_offerings" "gpu" {
  location_type = "availability-zone"

  filter {
    name   = "instance-type"
    values = [var.instance_type]
  }
}

data "aws_ssm_parameter" "ubuntu_ami" {
  name = var.ami_ssm_parameter
}

# ------------------------------------------------------------------ network: one VPC, one public subnet
resource "aws_vpc" "this" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${var.name_prefix}-vpc" }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = "${var.name_prefix}-igw" }
}

resource "aws_subnet" "public" {
  vpc_id                  = aws_vpc.this.id
  cidr_block              = cidrsubnet(var.vpc_cidr, 8, 1)
  availability_zone       = local.az
  map_public_ip_on_launch = false # the instance gets the Elastic IP
  tags                    = { Name = "${var.name_prefix}-public" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.this.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.this.id
  }

  tags = { Name = "${var.name_prefix}-public" }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

# S3 gateway endpoint (no charge): stage / app downloads and backups stay on the AWS network.
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.this.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.public.id]
  tags              = { Name = "${var.name_prefix}-s3" }
}

# ------------------------------------------------------------------ firewall
resource "aws_security_group" "twin" {
  name        = "${var.name_prefix}-sg"
  description = "Supermarket twin: dashboard HTTPS + WebRTC media"
  vpc_id      = aws_vpc.this.id
  tags        = { Name = "${var.name_prefix}-sg" }
}

# Dashboard + WebRTC signalling (Caddy proxies wss://<host>/signal/ to Kit's 49100 on localhost).
resource "aws_vpc_security_group_ingress_rule" "https" {
  for_each          = toset(var.allowed_cidrs)
  security_group_id = aws_security_group.twin.id
  description       = "Dashboard HTTPS + WebRTC signalling (wss)"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = each.value
}

# HTTP: Let's Encrypt HTTP-01 challenge + redirect to HTTPS.
resource "aws_vpc_security_group_ingress_rule" "http" {
  for_each          = toset(local.http_cidrs)
  security_group_id = aws_security_group.twin.id
  description       = "HTTP redirect / ACME challenge"
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  cidr_ipv4         = each.value
}

# WebRTC video / input (Isaac Sim 5.0 livestream media port; fixed in 5.0).
resource "aws_vpc_security_group_ingress_rule" "webrtc_media" {
  for_each          = toset(var.allowed_cidrs)
  security_group_id = aws_security_group.twin.id
  description       = "Isaac Sim WebRTC media"
  ip_protocol       = "udp"
  from_port         = 47998
  to_port           = 47998
  cidr_ipv4         = each.value
}

resource "aws_vpc_security_group_ingress_rule" "ssh" {
  for_each          = var.ssh_key_name != "" ? toset(var.ssh_cidrs) : toset([])
  security_group_id = aws_security_group.twin.id
  description       = "SSH (optional)"
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
  cidr_ipv4         = each.value
}

resource "aws_vpc_security_group_egress_rule" "all" {
  security_group_id = aws_security_group.twin.id
  description       = "Outbound: packages, nvcr.io, Isaac Sim assets / extensions, AWS APIs"
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}

# ------------------------------------------------------------------ the GPU instance
resource "aws_instance" "twin" {
  count = local.instance_count

  ami                                  = data.aws_ssm_parameter.ubuntu_ami.value
  instance_type                        = var.instance_type
  subnet_id                            = aws_subnet.public.id
  vpc_security_group_ids               = [aws_security_group.twin.id]
  iam_instance_profile                 = aws_iam_instance_profile.twin.name
  key_name                             = var.ssh_key_name != "" ? var.ssh_key_name : null
  instance_initiated_shutdown_behavior = "stop" # 'poweroff' inside = stopped instance, not terminated
  monitoring                           = false

  metadata_options {
    http_tokens                 = "required" # IMDSv2 only
    http_put_response_hop_limit = 1
    instance_metadata_tags      = "disabled"
  }

  root_block_device {
    volume_type           = "gp3"
    volume_size           = var.root_volume_gb
    encrypted             = true
    delete_on_termination = true # data/ files are backed up to S3
  }

  user_data = templatefile("${path.module}/user_data.sh.tftpl", {
    region = var.region
    bucket = aws_s3_bucket.twin.bucket
  })
  user_data_replace_on_change = false

  tags = { Name = "${var.name_prefix}-gpu" }

  # The instance must find its scripts + config in S3 on first boot.
  depends_on = [aws_s3_object.instance_files, aws_s3_object.config, aws_route_table_association.public]

  lifecycle {
    ignore_changes = [ami] # a newer Ubuntu AMI must not replace the running twin
  }
}

resource "aws_eip" "twin" {
  count  = local.instance_count
  domain = "vpc"
  tags   = { Name = "${var.name_prefix}-eip" }
}

resource "aws_eip_association" "twin" {
  count         = local.instance_count
  instance_id   = aws_instance.twin[0].id
  allocation_id = aws_eip.twin[0].id
}

resource "aws_route53_record" "twin" {
  count   = var.create_instance && local.use_domain && var.route53_zone_id != "" ? 1 : 0
  zone_id = var.route53_zone_id
  name    = var.domain_name
  type    = "A"
  ttl     = 300
  records = [aws_eip.twin[0].public_ip]
}
