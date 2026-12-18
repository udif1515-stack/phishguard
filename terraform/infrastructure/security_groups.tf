resource "aws_security_group" "alb" {
  name        = "${local.name}-alb"
  description = "Restricted demo HTTP entry point"
  vpc_id      = aws_vpc.demo.id

  tags = { Name = "${local.name}-alb" }
}

resource "aws_security_group" "ec2" {
  name        = "${local.name}-ec2"
  description = "PhishGuard application workers"
  vpc_id      = aws_vpc.demo.id

  tags = { Name = "${local.name}-ec2" }
}

# No outbound rules are needed for replies to established database sessions.
resource "aws_security_group" "rds" {
  name        = "${local.name}-rds"
  description = "Private PhishGuard PostgreSQL database"
  vpc_id      = aws_vpc.demo.id

  tags = { Name = "${local.name}-rds" }
}

resource "aws_vpc_security_group_ingress_rule" "demo_http" {
  for_each = var.trusted_demo_cidrs

  security_group_id = aws_security_group.alb.id
  description       = "Allow trusted demo clients to submit synthetic messages over HTTP"
  cidr_ipv4         = each.value
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
}

resource "aws_vpc_security_group_egress_rule" "alb_to_app" {
  security_group_id            = aws_security_group.alb.id
  description                  = "Forward requests and health checks to the application"
  referenced_security_group_id = aws_security_group.ec2.id
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

resource "aws_vpc_security_group_ingress_rule" "app_from_alb" {
  security_group_id            = aws_security_group.ec2.id
  description                  = "Accept Gunicorn traffic only from the load balancer"
  referenced_security_group_id = aws_security_group.alb.id
  ip_protocol                  = "tcp"
  from_port                    = 8000
  to_port                      = 8000
}

resource "aws_vpc_security_group_egress_rule" "app_https" {
  security_group_id = aws_security_group.ec2.id
  description       = "Allow HTTPS for registry image pulls and AWS service APIs without VPC endpoints"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_egress_rule" "app_to_db" {
  security_group_id            = aws_security_group.ec2.id
  description                  = "Connect to the dedicated scan history database"
  referenced_security_group_id = aws_security_group.rds.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_vpc_security_group_ingress_rule" "db_from_app" {
  security_group_id            = aws_security_group.rds.id
  description                  = "Accept PostgreSQL sessions only from application workers"
  referenced_security_group_id = aws_security_group.ec2.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}
