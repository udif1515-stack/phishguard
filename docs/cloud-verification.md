# Cloud verification

Local Docker tests took place on December 18, 2026; AWS deployment, verification and cleanup followed on December 19 in Europe (Stockholm), `eu-north-1`. Only synthetic email inputs were used.

## Deployment

- Built a Linux amd64 image, verified UID/GID 10001 and ran two healthy application containers with shared local PostgreSQL 16. Schema initialization succeeded and the database contained EML 65 High and TXT 20 Medium results.
- Provisioned ECR, pushed the image and deployed its immutable digest through Terraform.
- Two Amazon Linux 2023 t3.micro instances ran Docker/Gunicorn across eu-north-1a and eu-north-1b behind an ALB. Private Single-AZ PostgreSQL 16 RDS used db.t4g.micro and encrypted 20 GiB gp3 storage.
- The initial Auto Scaling launch could not assume its service-linked role. Subsequent launches succeeded without broadening app-role permissions; IAM propagation is plausible, not proven.
- SSM showed the instances online while cloud-init was still pulling the image. Both targets and log streams subsequently became available. A reviewed follow-up Terraform plan completed the dashboard and CPU alarm.
- Schema initialization was performed once via SSM, then an ALB scan scored 65 High and was committed to history.

Evidence: [application](screenshots/02-application-scan-result.png), [EC2](screenshots/04-infrastructure-ec2-instances.png), [RDS](screenshots/05-infrastructure-rds-database.png).

## Monitoring

| Signal | Observation |
|---|---|
| EC2 | Average/maximum CPU and instance status failures |
| ALB | Healthy/unhealthy targets; requests; target 2XX, 4XX, 5XX and ALB 5XX; p95 target response time |
| RDS | CPU, connections and free storage |
| Logs | Gunicorn status, PID, bytes and timing in per-instance streams |
| Alarms | Healthy targets below 2 for 2/3 minutes; average CPU at least 80% for 3 five-minute periods; combined-server-error count at least 5 for 2/3 minutes |

Successful health requests and deliberate missing-path requests generated HTTP 200 and 404 responses. Dashboard and logs were inspected. Alarms are state-only, without notification actions.

## Controlled failure

Stopped the application container on one EC2 host using SSM while the other remained healthy.

| Stage | Actual result |
|---|---|
| Initial health | Two healthy ALB targets |
| First 15 health requests | 9 HTTP 200, 6 HTTP 502 |
| After unhealthy target removal/draining | All 10 subsequent health requests returned HTTP 200 |
| Degraded operation | A TXT scan scored 20 Medium and shared history retained the previous scan |
| Replacement | ASG terminated the unhealthy host and launched a replacement |
| Recovery | Both targets healthy; new log stream visible; all three alarms OK |

ASG replacement activity was recorded at 09:57:39 UTC. The healthy-target alarm entered ALARM at 10:00:08 UTC and returned to OK at 10:08:08 UTC. EC2 status checks remained healthy, consistent with an application-level failure. The 5XX spike did not satisfy the sustained server-error alarm threshold. The observed transient 502 responses mean this was not zero-downtime failover. The Single-AZ database was not subjected to failover testing.

See [history](screenshots/03-application-scan-history.png), [failure dashboard](screenshots/09-recovery-dashboard-during-failure.png), [target health recovery](screenshots/12-recovery-target-health.png) and [recovered alarms](screenshots/13-recovery-alarms-normal.png).

## Performance (bonus)

After recovery, PowerShell sent synthetic POST requests to `/api/scan` through the ALB. The baseline used 20 sequential requests; four concurrent workers sent 60 each. Client-side latency includes network and database time; p95 uses nearest rank.

| Test | Success | Average (ms) | p95 (ms) | Max (ms) |
|---|---|---:|---:|---:|
| Sequential | 20/20 | 254.62 | 268.04 | 348.12 |
| Four concurrent workers | 240/240 | 183.22 | 182.59 | 588.10 |

All 260 requests succeeded. The dashboard showed increased traffic and database connections, two healthy targets and no new 5XX spike during the test. The lower average with concurrency may reflect warm-up or network variation; it is not proof of a performance improvement. This limited synthetic run does not establish capacity, a production SLO or absence of short CPU spikes. No optimization or cache was justified by the observed results.

See [performance results](screenshots/14-performance-test-results.png) and [dashboard](screenshots/15-performance-dashboard-after-test.png).

## Cleanup and cost

The dedicated AWS account remained on the Free plan; the assignment team clarified that temporary card verification was permitted. The credit snapshot was delayed and is not evidence of final cost; confirm the final amount in Billing against the $100 assignment cap.

Saved Terraform destruction plans were applied in order: infrastructure (38 destroyed) and registry (2 destroyed). This is equivalent to applying a reviewed `terraform destroy` plan. AWS CLI returned empty arrays for active tagged EC2 instances, demo RDS, ALB, ASG and ECR. The operator also confirmed empty results for the demo CloudWatch log groups, metric alarms, dashboards and tagged EBS volumes. Synthetic RDS data, logs and the cloud image were intentionally removed. Local source, configuration, screenshots and image remain.

## Live demo checklist

Follow the [README deployment sequence](../README.md#deploy-to-aws). Authenticate with temporary AWS credentials, confirm the region and Free plan, and allow RDS provisioning time. The registry must exist before the image is pushed:

```powershell
# From terraform/registry after apply:
$repo = terraform output -raw repository_url
$registry = ($repo -split '/')[0]
Set-Location ../..
docker tag phishguard:1.0 "${repo}:1.0"
# Use a unique tag if another image already exists under 1.0.
# In Windows PowerShell 5.1, cmd avoids the native pipeline encoding issue:
cmd /c "aws ecr get-login-password --region eu-north-1 --profile phishguard | docker login --username AWS --password-stdin $registry"
docker push "${repo}:1.0"
```

If Windows Credential Manager rejects ECR credential storage, isolate the Docker authentication configuration temporarily instead of changing global Docker settings. Protect and delete that config immediately after the push. Use the pushed digest as `image_digest` and deploy the infrastructure root in the same region.

Check both targets, initialize the database once via SSM, then verify `/api/stats`, two scans and history through the ALB. Show CloudWatch widgets, logs and alarm thresholds; explain the failure and performance evidence. If repeating a failure live, allow the ASG to recover.

At the end, destroy infrastructure before the registry and confirm removal with Terraform state and AWS CLI checks. Clear temporary secrets and check delayed billing. Do not commit credentials, state, saved plans or private billing screenshots.
