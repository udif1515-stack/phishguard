variable "aws_region" {
  description = "AWS Region for the PhishGuard demo. Use the same Region in both roots."
  type        = string
  nullable    = false

  validation {
    condition     = length(trimspace(var.aws_region)) > 0 && trimspace(var.aws_region) == var.aws_region
    error_message = "Supply a nonempty AWS Region without surrounding spaces."
  }
}
