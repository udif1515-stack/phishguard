variable "aws_region" {
  description = "AWS Region for the PhishGuard demo. Use the same Region in both roots."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^[a-z]{2}(-[a-z0-9]+)+-[0-9]+$", var.aws_region))
    error_message = "Supply an AWS Region name such as us-east-1."
  }
}

variable "availability_zones" {
  description = "Two distinct standard Availability Zone names available to your account in aws_region."
  type        = list(string)
  nullable    = false

  validation {
    condition = length(var.availability_zones) == 2 && length(distinct(var.availability_zones)) == 2 && alltrue([
      for zone in var.availability_zones : try(
        startswith(zone, var.aws_region) && can(regex("^[a-z]$", trimprefix(zone, var.aws_region))), false
      )
    ])
    error_message = "Provide two distinct standard Availability Zones in the selected AWS Region."
  }
}

variable "trusted_demo_cidrs" {
  description = "Explicit trusted IPv4 networks allowed to reach demo HTTP. Prefer individual public /32 addresses."
  type        = set(string)
  nullable    = false

  validation {
    condition = length(var.trusted_demo_cidrs) > 0 && alltrue([
      for cidr in var.trusted_demo_cidrs : try(
        can(cidrnetmask(cidr)) && cidrhost(cidr, 0) == split("/", cidr)[0] && tonumber(split("/", cidr)[1]) > 0,
        false
      )
    ])
    error_message = "Supply at least one valid IPv4 network CIDR. Host bits must be zero and /0 is prohibited."
  }
}

variable "instance_type" {
  description = "Small x86_64 EC2 type for each of the two application hosts."
  type        = string
  default     = "t3.micro"
  nullable    = false
}

variable "db_instance_class" {
  description = "Single-AZ PostgreSQL instance class available in the chosen Region."
  type        = string
  default     = "db.t4g.micro"
  nullable    = false
}

variable "image_digest" {
  description = "Published linux/amd64 PhishGuard image digest in the demo ECR repository."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("^sha256:[0-9a-f]{64}$", var.image_digest))
    error_message = "Supply the immutable sha256 digest from ECR, including the sha256 prefix."
  }
}

variable "db_password" {
  description = "Runtime input from a secret manager for the demo PostgreSQL owner. Never save in tfvars."
  type        = string
  nullable    = false
  sensitive   = true
  ephemeral   = true

  validation {
    condition     = can(regex("^[A-Za-z0-9._~-]{24,128}$", var.db_password))
    error_message = "Use a generated 24-128 character password with letters, numbers and URL-safe . _ ~ - characters only."
  }
}

variable "db_credential_version" {
  description = "Increment when rotating the write-only password or changing connection settings."
  type        = number
  default     = 1
  nullable    = false

  validation {
    condition     = var.db_credential_version >= 1 && floor(var.db_credential_version) == var.db_credential_version
    error_message = "Use a positive integer credential version."
  }
}
