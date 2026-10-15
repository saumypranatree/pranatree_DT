terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  # State is local by default (terraform.tfstate next to this file - keep it safe, it is not in git).
  # For a team, use an S3 backend instead, e.g.:
  # backend "s3" {
  #   bucket       = "<your-tf-state-bucket>"
  #   key          = "supermarket-twin/terraform.tfstate"
  #   region       = "ap-south-1"
  #   use_lockfile = true
  # }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = var.name_prefix
      ManagedBy = "terraform"
    }
  }
}
