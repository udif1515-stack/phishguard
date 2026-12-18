resource "aws_ecr_repository" "phishguard" {
  name                 = "phishguard-demo"
  image_tag_mutability = "IMMUTABLE"
  # Only for this disposable demo. Destroying the repository also deletes its images.
  force_delete = true

  encryption_configuration {
    encryption_type = "AES256"
  }

  tags = {
    Name = "phishguard-demo"
  }
}

resource "aws_ecr_lifecycle_policy" "retention" {
  repository = aws_ecr_repository.phishguard.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Expire older images beyond the three most recent pushes"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 3
      }
      action = { type = "expire" }
    }]
  })
}
