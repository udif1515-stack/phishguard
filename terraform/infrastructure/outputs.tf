output "vpc_id" {
  description = "Dedicated PhishGuard demo VPC."
  value       = aws_vpc.demo.id
}

output "public_subnet_ids" {
  description = "Public subnet IDs keyed by Availability Zone for the ALB and application."
  value       = { for zone, subnet in aws_subnet.public : zone => subnet.id }
}

output "database_subnet_ids" {
  description = "Private database subnet IDs keyed by Availability Zone."
  value       = { for zone, subnet in aws_subnet.database : zone => subnet.id }
}

output "security_group_ids" {
  description = "Security groups for the load balancer, application and database."
  value = {
    alb = aws_security_group.alb.id
    ec2 = aws_security_group.ec2.id
    rds = aws_security_group.rds.id
  }
}

output "route_table_ids" {
  description = "Route table IDs for public and private database subnets."
  value = {
    public   = aws_route_table.public.id
    database = aws_route_table.database.id
  }
}

output "internet_gateway_id" {
  description = "Internet Gateway serving only the public route table."
  value       = aws_internet_gateway.public.id
}

output "alb_url" {
  description = "Restricted HTTP URL for synthetic demonstration traffic only."
  value       = "http://${aws_lb.app.dns_name}"
}

output "asg_name" {
  description = "Application Auto Scaling group to locate the two SSM targets."
  value       = aws_autoscaling_group.app.name
}

output "target_group_arn" {
  description = "Application target group for checking ALB target health."
  value       = aws_lb_target_group.app.arn
}

output "rds_endpoint" {
  description = "Private PostgreSQL host and port without credentials."
  value       = aws_db_instance.app.endpoint
}
