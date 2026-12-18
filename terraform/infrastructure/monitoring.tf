resource "aws_cloudwatch_log_group" "app" {
  name              = "/${local.name}/application"
  retention_in_days = 3
}

locals {
  dashboard_panels = [
    {
      title  = "EC2 group CPU (%)"
      period = 300
      metrics = [
        ["AWS/EC2", "CPUUtilization", "AutoScalingGroupName", aws_autoscaling_group.app.name, { stat = "Average", label = "CPUUtilization (Average)" }],
        ["AWS/EC2", "CPUUtilization", "AutoScalingGroupName", aws_autoscaling_group.app.name, { stat = "Maximum", label = "CPUUtilization (Maximum)" }]
      ]
    },
    {
      title  = "EC2 status check failed (0 or 1)"
      period = 60
      metrics = [
        ["AWS/EC2", "StatusCheckFailed", "AutoScalingGroupName", aws_autoscaling_group.app.name, { stat = "Maximum", label = "StatusCheckFailed (Maximum)" }]
      ]
    },
    {
      title  = "ALB target health"
      period = 60
      metrics = [
        ["AWS/ApplicationELB", "HealthyHostCount", "LoadBalancer", aws_lb.app.arn_suffix, "TargetGroup", aws_lb_target_group.app.arn_suffix, { stat = "Minimum", label = "HealthyHostCount (Minimum)" }],
        ["AWS/ApplicationELB", "UnHealthyHostCount", "LoadBalancer", aws_lb.app.arn_suffix, "TargetGroup", aws_lb_target_group.app.arn_suffix, { stat = "Maximum", label = "UnHealthyHostCount (Maximum)" }]
      ]
    },
    {
      title  = "ALB requests and target responses"
      period = 60
      metrics = [
        ["AWS/ApplicationELB", "RequestCount", "LoadBalancer", aws_lb.app.arn_suffix, { stat = "Sum", label = "RequestCount (Sum)" }],
        ["AWS/ApplicationELB", "HTTPCode_Target_2XX_Count", "LoadBalancer", aws_lb.app.arn_suffix, "TargetGroup", aws_lb_target_group.app.arn_suffix, { stat = "Sum", label = "HTTPCode_Target_2XX_Count (Sum)" }],
        ["AWS/ApplicationELB", "HTTPCode_Target_4XX_Count", "LoadBalancer", aws_lb.app.arn_suffix, "TargetGroup", aws_lb_target_group.app.arn_suffix, { stat = "Sum", label = "HTTPCode_Target_4XX_Count (Sum)" }]
      ]
    },
    {
      title  = "Target and load balancer errors"
      period = 60
      metrics = [
        ["AWS/ApplicationELB", "HTTPCode_Target_5XX_Count", "LoadBalancer", aws_lb.app.arn_suffix, "TargetGroup", aws_lb_target_group.app.arn_suffix, { stat = "Sum", label = "HTTPCode_Target_5XX_Count (Sum)" }],
        ["AWS/ApplicationELB", "HTTPCode_ELB_5XX_Count", "LoadBalancer", aws_lb.app.arn_suffix, { stat = "Sum", label = "HTTPCode_ELB_5XX_Count (Sum)" }]
      ]
    },
    {
      title  = "ALB target response time (seconds)"
      period = 60
      metrics = [
        ["AWS/ApplicationELB", "TargetResponseTime", "LoadBalancer", aws_lb.app.arn_suffix, "TargetGroup", aws_lb_target_group.app.arn_suffix, { stat = "p95", label = "TargetResponseTime (p95)" }]
      ]
    },
    {
      title  = "RDS CPU (%)"
      period = 60
      metrics = [
        ["AWS/RDS", "CPUUtilization", "DBInstanceIdentifier", aws_db_instance.app.identifier, { stat = "Average", label = "CPUUtilization (Average)" }]
      ]
    },
    {
      title  = "RDS connections"
      period = 60
      metrics = [
        ["AWS/RDS", "DatabaseConnections", "DBInstanceIdentifier", aws_db_instance.app.identifier, { stat = "Maximum", label = "DatabaseConnections (Maximum)" }]
      ]
    },
    {
      title  = "RDS free storage (bytes)"
      period = 60
      metrics = [
        ["AWS/RDS", "FreeStorageSpace", "DBInstanceIdentifier", aws_db_instance.app.identifier, { stat = "Minimum", label = "FreeStorageSpace (Minimum)" }]
      ]
    }
  ]
}

resource "aws_cloudwatch_dashboard" "app" {
  dashboard_name = "${local.name}-${var.aws_region}"

  dashboard_body = jsonencode({
    periodOverride = "inherit"
    widgets = [
      for index, panel in local.dashboard_panels : {
        type   = "metric"
        x      = (index % 3) * 8
        y      = floor(index / 3) * 6
        width  = 8
        height = 6
        properties = {
          title   = panel.title
          region  = var.aws_region
          view    = "timeSeries"
          period  = panel.period
          metrics = panel.metrics
        }
      }
    ]
  })
}

resource "aws_cloudwatch_metric_alarm" "healthy_targets" {
  alarm_name          = "${local.name}-healthy-targets"
  alarm_description   = "Fewer than two healthy targets for two of three minutes."
  namespace           = "AWS/ApplicationELB"
  metric_name         = "HealthyHostCount"
  statistic           = "Minimum"
  period              = 60
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  threshold           = 2
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"

  dimensions = {
    LoadBalancer = aws_lb.app.arn_suffix
    TargetGroup  = aws_lb_target_group.app.arn_suffix
  }
}

resource "aws_cloudwatch_metric_alarm" "cpu" {
  alarm_name          = "${local.name}-ec2-cpu"
  alarm_description   = "Average ASG CPU at or above 80 percent for three five-minute periods."
  namespace           = "AWS/EC2"
  metric_name         = "CPUUtilization"
  statistic           = "Average"
  period              = 300
  evaluation_periods  = 3
  datapoints_to_alarm = 3
  threshold           = 80
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "missing"

  dimensions = {
    AutoScalingGroupName = aws_autoscaling_group.app.name
  }
}

resource "aws_cloudwatch_metric_alarm" "server_errors" {
  alarm_name          = "${local.name}-server-errors"
  alarm_description   = "At least five combined load balancer and target 5XX responses in two of three minutes."
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  threshold           = 5
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"

  metric_query {
    id          = "server_errors"
    expression  = "target_errors + alb_errors"
    label       = "Combined server errors"
    return_data = true
  }

  metric_query {
    id = "target_errors"

    metric {
      namespace   = "AWS/ApplicationELB"
      metric_name = "HTTPCode_Target_5XX_Count"
      stat        = "Sum"
      period      = 60

      dimensions = {
        LoadBalancer = aws_lb.app.arn_suffix
        TargetGroup  = aws_lb_target_group.app.arn_suffix
      }
    }
  }

  metric_query {
    id = "alb_errors"

    metric {
      namespace   = "AWS/ApplicationELB"
      metric_name = "HTTPCode_ELB_5XX_Count"
      stat        = "Sum"
      period      = 60

      dimensions = {
        LoadBalancer = aws_lb.app.arn_suffix
      }
    }
  }
}
