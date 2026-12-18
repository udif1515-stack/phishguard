resource "aws_db_subnet_group" "app" {
  name       = local.name
  subnet_ids = [for subnet in aws_subnet.database : subnet.id]

  tags = { Name = "${local.name}-db" }
}

resource "aws_db_parameter_group" "tls" {
  name   = "${local.name}-pg16"
  family = "postgres16"

  parameter {
    name         = "rds.force_ssl"
    value        = "1"
    apply_method = "pending-reboot"
  }

  tags = { Name = "${local.name}-pg16" }
}

resource "aws_db_instance" "app" {
  identifier               = local.name
  engine                   = "postgres"
  engine_version           = "16"
  engine_lifecycle_support = "open-source-rds-extended-support-disabled"
  instance_class           = var.db_instance_class
  db_name                  = "phishguard"
  username                 = "phishguard_owner"
  password_wo              = var.db_password
  password_wo_version      = var.db_credential_version
  port                     = 5432
  allocated_storage        = 20
  storage_type             = "gp3"
  storage_encrypted        = true
  multi_az                 = false
  publicly_accessible      = false
  db_subnet_group_name     = aws_db_subnet_group.app.name
  parameter_group_name     = aws_db_parameter_group.tls.name
  vpc_security_group_ids   = [aws_security_group.rds.id]

  # Demo only. Apply rotations promptly and discard backups during final cleanup.
  apply_immediately        = true
  backup_retention_period  = 1
  delete_automated_backups = true
  deletion_protection      = false
  skip_final_snapshot      = true

  tags = { Name = "${local.name}-db" }
}

resource "aws_ssm_parameter" "database" {
  name        = "/${local.name}/database-url"
  description = "PhishGuard PostgreSQL connection with verified RDS TLS"
  type        = "SecureString"
  tier        = "Standard"

  value_wo         = "postgresql+psycopg://${aws_db_instance.app.username}:${var.db_password}@${aws_db_instance.app.endpoint}/${aws_db_instance.app.db_name}?sslmode=verify-full&sslrootcert=/etc/phishguard/rds.pem"
  value_wo_version = var.db_credential_version

  tags = { Name = "${local.name}-database-url" }
}
