data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

data "aws_ec2_instance_type" "app" {
  instance_type = var.instance_type
}

resource "aws_launch_template" "app" {
  name_prefix   = "${local.name}-"
  image_id      = data.aws_ssm_parameter.al2023.value
  instance_type = var.instance_type

  lifecycle {
    precondition {
      condition     = contains(data.aws_ec2_instance_type.app.supported_architectures, "x86_64")
      error_message = "Choose an x86_64 instance type for the AL2023 AMI and linux/amd64 image."
    }
  }

  iam_instance_profile {
    name = aws_iam_instance_profile.app.name
  }

  network_interfaces {
    device_index                = 0
    associate_public_ip_address = true
    delete_on_termination       = true
    security_groups             = [aws_security_group.ec2.id]
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  monitoring {
    enabled = false
  }

  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      encrypted             = true
      delete_on_termination = true
      volume_type           = "gp3"
      volume_size           = 12
    }
  }

  dynamic "credit_specification" {
    for_each = can(regex("^(t2|t3|t3a)\\.", var.instance_type)) ? [1] : []
    content {
      cpu_credits = "standard"
    }
  }

  # Keep the Linux shebang and shell continuations valid on Windows checkouts.
  user_data = base64encode(replace(templatefile("${path.module}/bootstrap.sh.tftpl", {
    region             = var.aws_region
    repository_url     = data.aws_ecr_repository.app.repository_url
    image_digest       = var.image_digest
    parameter_name     = aws_ssm_parameter.database.name
    credential_version = var.db_credential_version
    log_group          = aws_cloudwatch_log_group.app.name
  }), "\r\n", "\n"))

  tag_specifications {
    resource_type = "volume"
    tags          = { Name = "${local.name}-root", Project = "PhishGuard", Environment = "demo", ManagedBy = "Terraform" }
  }

  tags = { Name = "${local.name}-launch" }
}

resource "aws_autoscaling_group" "app" {
  name                      = local.name
  min_size                  = 2
  desired_capacity          = 2
  max_size                  = 2
  vpc_zone_identifier       = [for subnet in aws_subnet.public : subnet.id]
  target_group_arns         = [aws_lb_target_group.app.arn]
  health_check_type         = "ELB"
  health_check_grace_period = 600
  wait_for_capacity_timeout = "15m"

  launch_template {
    id      = aws_launch_template.app.id
    version = aws_launch_template.app.latest_version
  }

  # Replace one host at a time on a new template version, without a surge instance.
  instance_refresh {
    strategy = "Rolling"
    preferences {
      min_healthy_percentage = 50
      max_healthy_percentage = 100
      instance_warmup        = 300
    }
  }

  dynamic "tag" {
    for_each = {
      Name        = "${local.name}-app"
      Project     = "PhishGuard"
      Environment = "demo"
      ManagedBy   = "Terraform"
      Component   = "infrastructure"
    }
    content {
      key                 = tag.key
      value               = tag.value
      propagate_at_launch = true
    }
  }

  depends_on = [
    aws_lb_listener.http,
    aws_iam_role_policy.app,
    aws_vpc_security_group_egress_rule.app_https,
    aws_vpc_security_group_egress_rule.alb_to_app,
    aws_vpc_security_group_ingress_rule.app_from_alb,
    aws_vpc_security_group_egress_rule.app_to_db,
    aws_vpc_security_group_ingress_rule.db_from_app
  ]
}
