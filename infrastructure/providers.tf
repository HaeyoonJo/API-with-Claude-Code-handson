terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source = "hashicorp/aws"
      # 6.0 or later: data.aws_region.current.region replaces the deprecated .name.
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
    null = {
      source  = "hashicorp/null"
      version = "~> 3.2"
    }
  }
}

# No region argument on purpose: the provider reads AWS_REGION from the environment,
# and credentials come from the instance role.
provider "aws" {
  default_tags {
    tags = {
      Name        = var.workshop_stack_base_name
      Environment = "Workshop"
      Project     = "Serverless with AI"
    }
  }
}

data "aws_region" "current" {}

data "aws_caller_identity" "current" {}
