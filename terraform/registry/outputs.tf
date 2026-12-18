output "repository_url" {
  description = "Private ECR repository URL for a later image push."
  value       = aws_ecr_repository.phishguard.repository_url
}
