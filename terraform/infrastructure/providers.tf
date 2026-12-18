terraform {
  # Write-only database and Parameter Store arguments require Terraform 1.11.
  required_version = ">= 1.11.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  backend "local" {
    path = "infrastructure.tfstate"
  }
}

provider "aws" {
  region = var.aws_region

  default_tags {
    tags = {
      Project     = "PhishGuard"
      Environment = "demo"
      ManagedBy   = "Terraform"
      Component   = "infrastructure"
    }
  }
}
