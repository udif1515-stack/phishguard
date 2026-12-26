# Live demo runbook

Windows PowerShell 5.1 · AWS Stockholm (eu-north-1) · PhishGuard

This runbook recreates the demo on the same laptop using the repository's existing Terraform configuration. In the December 26 rehearsal, the infrastructure apply took 10 minutes 13 seconds; allow additional time for container bootstrap, CloudWatch and replacement. Commands are grouped by stage: run one block, inspect its output, then continue. Use only synthetic sample emails.

## 1. Before the interview

The recommended starting point is an existing ECR repository with image tag 1.0, but no running application infrastructure. Keep both Terraform state directories on this laptop; never commit state, plans, credentials or private billing information. If infrastructure already exists, do not regenerate the database password or recreate the stack blindly.

~~~powershell
cd ([Environment]::GetFolderPath("Desktop"))
cd phishguard
git pull --ff-only
git status --short
docker info --format "{{.OSType}}"
aws sts get-caller-identity --profile phishguard
~~~

If the AWS session expired, run the following, open the generated URL while signed in to the correct AWS account, and paste the authorization code into PowerShell (never into chat or GitHub):

~~~powershell
aws login --profile phishguard --region eu-north-1 --remote
aws sts get-caller-identity --profile phishguard
~~~

Confirm that the account is the intended demo account, still on the Free plan, and has enough credits in [Billing](https://console.aws.amazon.com/billing/home). Do not upgrade the account. Credits and cost information may be delayed.

~~~powershell
$env:AWS_PROFILE = "phishguard"
$env:TF_VAR_aws_region = "eu-north-1"
$digest = aws ecr describe-images --repository-name phishguard-demo --image-ids imageTag=1.0 --region eu-north-1 --profile phishguard --query "imageDetails[0].imageDigest" --output text --no-cli-pager
$digest
~~~

Expected: a sha256 digest. If the repository or image is missing, stop and follow the fallback at the end before continuing. No Docker build/push is needed if the image already exists.

## 2. Deploy the application infrastructure live

From the repository root, in the **same PowerShell window**:

~~~powershell
cd terraform/infrastructure
$env:TF_VAR_availability_zones = '["eu-north-1a","eu-north-1b"]'
$ip = (Invoke-RestMethod "https://checkip.amazonaws.com").Trim()
$env:TF_VAR_trusted_demo_cidrs = ConvertTo-Json -InputObject @("$ip/32") -Compress
$env:TF_VAR_instance_type = "t3.micro"
$env:TF_VAR_db_instance_class = "db.t4g.micro"
$env:TF_VAR_image_digest = $digest
$env:TF_VAR_db_credential_version = "1"

# Fresh deployment only: generate a runtime password without printing it.
$bytes = New-Object byte[] 32
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($bytes)
$rng.Dispose()
$env:TF_VAR_db_password = [BitConverter]::ToString($bytes).Replace("-", "")
Remove-Variable bytes

terraform init -lockfile=readonly
terraform plan -out infrastructure.tfplan
~~~

On a fresh stack, expect **38 to add, 0 to change, 0 to destroy**. Inspect the plan before applying. If it differs unexpectedly, stop and investigate.

~~~powershell
Measure-Command { terraform apply "infrastructure.tfplan" | Out-Host }
~~~

Check that Terraform reports Apply complete. Keep the PowerShell window open until cleanup: the database password is an ephemeral runtime input. At the office, the IP lookup above must use the office network, not an IP saved from home. If an already-running demo needs access from a new network, refresh the CIDR and review a new Terraform plan using the original runtime configuration; never open the ALB to all addresses.

## 3. Wait for healthy targets and initialize PostgreSQL

~~~powershell
$url = terraform output -raw alb_url
$tg = terraform output -raw target_group_arn

aws elbv2 describe-target-health --target-group-arn $tg --region eu-north-1 --profile phishguard --query "TargetHealthDescriptions[].{Instance:Target.Id,State:TargetHealth.State,Reason:TargetHealth.Reason}" --no-cli-pager
aws ssm describe-instance-information --region eu-north-1 --profile phishguard --query "InstanceInformationList[].{Instance:InstanceId,Status:PingStatus}" --no-cli-pager
~~~

Repeat the target health command after 1–2 minutes until there are two healthy targets. Newly launched instances may be online in SSM while cloud-init installs Docker and pulls the image.

If startup is slow, choose one target's current ID from the output and set $id to it. Diagnose, rather than recreate resources:

~~~powershell
$cmd = aws ssm send-command --instance-ids $id --document-name AWS-RunShellScript --parameters "commands=['cloud-init status --long','systemctl is-active docker','docker ps -a']" --region eu-north-1 --profile phishguard --query "Command.CommandId" --output text
Start-Sleep -Seconds 10
aws ssm get-command-invocation --command-id $cmd --instance-id $id --region eu-north-1 --profile phishguard --query "{Status:Status,Output:StandardOutputContent,Error:StandardErrorContent}" --no-cli-pager
~~~

Once both targets are healthy, initialize the shared schema from exactly one healthy instance:

~~~powershell
$id = aws elbv2 describe-target-health --target-group-arn $tg --region eu-north-1 --profile phishguard --query "TargetHealthDescriptions[?TargetHealth.State=='healthy'].Target.Id | [0]" --output text
$cmd = aws ssm send-command --instance-ids $id --document-name AWS-RunShellScript --parameters "commands=['docker exec phishguard python -m flask --app app init-db']" --region eu-north-1 --profile phishguard --query "Command.CommandId" --output text
Start-Sleep -Seconds 10
aws ssm get-command-invocation --command-id $cmd --instance-id $id --region eu-north-1 --profile phishguard --query "{Status:Status,Output:StandardOutputContent,Error:StandardErrorContent}" --no-cli-pager
~~~

Expected: Success and "Scan history schema is ready." If the command is still running, repeat the get-command-invocation command, not send-command.

## 4. Show the application and monitoring

~~~powershell
Invoke-RestMethod "$url/health"
Invoke-RestMethod "$url/api/stats"
Start-Process $url
~~~

Upload samples/high_risk.eml (65/100, High); show the points per indicator. Scan samples/low_risk.txt (20/100, Medium, despite its filename). Open Scan history and refresh to show persisted results. /health checks the web process; a successful scan/history request also exercises PostgreSQL.

Open [CloudWatch dashboard](https://eu-north-1.console.aws.amazon.com/cloudwatch/home?region=eu-north-1#dashboards:name=phishguard-demo-eu-north-1) and [Alarms](https://eu-north-1.console.aws.amazon.com/cloudwatch/home?region=eu-north-1#alarmsV2:). Use the 1h time range; show healthy targets, ALB requests/5XX/p95, EC2 CPU and RDS connections. The Alarms view shows three state-only alarms. Log group: /phishguard-demo/application.

~~~powershell
aws logs describe-log-streams --log-group-name "/phishguard-demo/application" --region eu-north-1 --profile phishguard --query "logStreams[].logStreamName" --no-cli-pager
~~~

## 5. Controlled failure: Detection and recovery

First ensure both ALB targets are healthy and both ASG hosts have been InService for at least 10 minutes (the health check grace period is 600 seconds). Launch activity end times help establish the elapsed time; wait longer if uncertain.

~~~powershell
aws autoscaling describe-scaling-activities --auto-scaling-group-name phishguard-demo --region eu-north-1 --profile phishguard --max-items 5 --query "Activities[].{Description:Description,Status:StatusCode,EndTime:EndTime}" --no-cli-pager
(Get-Date).ToUniversalTime()
~~~

Stop only one container, not the entire group. Run the following after verifying that two healthy targets are present:

~~~powershell
$id = aws elbv2 describe-target-health --target-group-arn $tg --region eu-north-1 --profile phishguard --query "TargetHealthDescriptions[?TargetHealth.State=='healthy'].Target.Id | [0]" --output text
$cmd = aws ssm send-command --instance-ids $id --document-name AWS-RunShellScript --parameters "commands=['docker stop phishguard']" --region eu-north-1 --profile phishguard --query "Command.CommandId" --output text
Start-Sleep -Seconds 5
aws ssm get-command-invocation --command-id $cmd --instance-id $id --region eu-north-1 --profile phishguard --query "{Status:Status,Output:StandardOutputContent}" --no-cli-pager
~~~

Expected: Success. Generate traffic while the ALB detects the failure:

~~~powershell
1..15 | ForEach-Object {
    curl.exe -s -o NUL -w "%{http_code}\n" --max-time 5 "$url/health"
    Start-Sleep -Seconds 2
}
aws elbv2 describe-target-health --target-group-arn $tg --region eu-north-1 --profile phishguard --query "TargetHealthDescriptions[].{Instance:Target.Id,State:TargetHealth.State,Reason:TargetHealth.Reason}" --no-cli-pager
~~~

Some transient 502s are possible until the unhealthy target is excluded. Once one target is unhealthy/draining and one remains healthy, repeat:

~~~powershell
1..10 | ForEach-Object {
    curl.exe -s -o NUL -w "%{http_code}\n" --max-time 5 "$url/health"
    Start-Sleep -Seconds 2
}
~~~

Expect consecutive 200s. Perform another synthetic scan in the browser and verify history remains accessible.

~~~powershell
aws autoscaling describe-scaling-activities --auto-scaling-group-name phishguard-demo --region eu-north-1 --profile phishguard --max-items 5 --query "Activities[].{Status:StatusCode,Description:Description,Cause:Cause}" --no-cli-pager
aws cloudwatch describe-alarms --alarm-name-prefix phishguard-demo --region eu-north-1 --profile phishguard --query "MetricAlarms[].{Name:AlarmName,State:StateValue}" --no-cli-pager
aws elbv2 describe-target-health --target-group-arn $tg --region eu-north-1 --profile phishguard --query "TargetHealthDescriptions[].{Instance:Target.Id,State:TargetHealth.State}" --no-cli-pager
~~~

Repeat these checks every 1–2 minutes as needed. Look for ASG terminating the original failed host and launching a new ID, HealthyHostCount dropping to 1, the healthy-target alarm entering ALARM, then both ALB targets healthy and all alarms returning to OK. CloudWatch is delayed; ASG InService alone does not prove the container is serving traffic. This tests application-host recovery, not database failover or zero-downtime availability. See [recorded evidence](cloud-verification.md#controlled-failure) if interview time is limited.

## 6. Cleanup after the demo

Keep the same PowerShell window and runtime variables. From terraform/infrastructure:

~~~powershell
terraform plan -destroy -out infrastructure-cleanup.tfplan
~~~

Review the plan. It should destroy the project infrastructure only (38 resources for the full deployment). This permanently deletes demo database contents and monitoring resources.

~~~powershell
terraform apply "infrastructure-cleanup.tfplan"
terraform state list

aws ec2 describe-instances --filters "Name=tag:Project,Values=PhishGuard" "Name=instance-state-name,Values=pending,running,stopping,stopped" --region eu-north-1 --profile phishguard --query "Reservations[].Instances[].InstanceId" --no-cli-pager
aws rds describe-db-instances --region eu-north-1 --profile phishguard --query "DBInstances[?DBInstanceIdentifier=='phishguard-demo'].DBInstanceIdentifier" --no-cli-pager
aws elbv2 describe-load-balancers --region eu-north-1 --profile phishguard --query "LoadBalancers[?LoadBalancerName=='phishguard-demo'].LoadBalancerName" --no-cli-pager
aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names phishguard-demo --region eu-north-1 --profile phishguard --query "AutoScalingGroups[].AutoScalingGroupName" --no-cli-pager
aws logs describe-log-groups --log-group-name-prefix "/phishguard-demo/" --region eu-north-1 --profile phishguard --query "logGroups[].logGroupName" --no-cli-pager
aws cloudwatch describe-alarms --alarm-name-prefix phishguard-demo --region eu-north-1 --profile phishguard --query "MetricAlarms[].AlarmName" --no-cli-pager
aws cloudwatch list-dashboards --dashboard-name-prefix phishguard-demo --region eu-north-1 --profile phishguard --query "DashboardEntries[].DashboardName" --no-cli-pager
aws ec2 describe-volumes --filters "Name=tag:Project,Values=PhishGuard" --region eu-north-1 --profile phishguard --query "Volumes[].VolumeId" --no-cli-pager
~~~

Expected: empty Terraform state and empty arrays. An API error is not proof of deletion: retry the affected check. If keeping ECR for a later demo, stop here; otherwise delete it too:

~~~powershell
cd ../registry
terraform plan -destroy -out registry-cleanup.tfplan
~~~

Review the two-resource destruction plan. ECR image deletion is intentional.

~~~powershell
terraform apply "registry-cleanup.tfplan"
terraform state list
aws ecr describe-repositories --region eu-north-1 --profile phishguard --query "repositories[?repositoryName=='phishguard-demo'].repositoryName" --no-cli-pager
Remove-Item Env:\TF_VAR_db_password -ErrorAction SilentlyContinue
~~~

Check delayed billing later. Preserve local source and Terraform state until deletion is verified; do not commit generated files.

## Fallback: ECR/image missing

Only needed if the repository/image was deleted. From project root:

~~~powershell
docker build --platform linux/amd64 -t phishguard:1.0 .
cd terraform/registry
terraform init -lockfile=readonly
terraform plan -out registry.tfplan
~~~

Review the registry plan and apply if appropriate. Expect two resources for a fresh registry.

~~~powershell
terraform apply "registry.tfplan"
$repo = terraform output -raw repository_url
$registry = ($repo -split "/")[0]
~~~

On Windows PowerShell 5.1, cmd preserves the password stream. The following temporary Docker config avoids the Windows credential-helper error without changing global Docker configuration; the ECR token is stored unencrypted in this temporary directory, so delete it promptly after pushing.

~~~powershell
$oldDockerConfig = $env:DOCKER_CONFIG
$env:DOCKER_CONFIG = Join-Path $env:TEMP ("phishguard-docker-" + [guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $env:DOCKER_CONFIG -Force | Out-Null
@{ auths = @{ $registry = @{} } } | ConvertTo-Json -Depth 4 -Compress | Set-Content -Path "$env:DOCKER_CONFIG\config.json" -Encoding ASCII
try {
    cmd /c "aws ecr get-login-password --region eu-north-1 --profile phishguard | docker login --username AWS --password-stdin $registry"
    if ($LASTEXITCODE -ne 0) { throw "ECR login failed" }
    docker tag phishguard:1.0 "$($repo):1.0"
    if ($LASTEXITCODE -ne 0) { throw "Docker tag failed" }
    docker push "$($repo):1.0"
    if ($LASTEXITCODE -ne 0) { throw "Docker push failed" }
} finally {
    docker logout $registry
    Remove-Item -LiteralPath $env:DOCKER_CONFIG -Recurse -Force
    if ($oldDockerConfig) { $env:DOCKER_CONFIG = $oldDockerConfig } else { Remove-Item Env:\DOCKER_CONFIG }
}
cd ../..
~~~

Do not overwrite an immutable tag. If tag 1.0 already exists, use the existing image if it is the correct release, or choose a new tag and query that tag's digest instead. Return to step 1 to retrieve the pushed digest.

