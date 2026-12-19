# PhishGuard — screenshot evidence

Selected screenshots from local testing (December 18, 2026) and AWS deployment and verification in eu-north-1 (December 19, 2026), organized by topic. All 15 screenshots are PNG.

## Application

| Screenshot | Evidence |
|---|---|
| [01-application-interface.png](01-application-interface.png) | Initial application interface during local Docker testing. |
| [02-application-scan-result.png](02-application-scan-result.png) | Cloud scan of a sample email: 65/100, High risk, saved to history. |
| [03-application-scan-history.png](03-application-scan-history.png) | Cloud scan history showing the original high-risk scan and the second scan performed during the controlled failure. |

## AWS infrastructure

| Screenshot | Evidence |
|---|---|
| [04-infrastructure-ec2-instances.png](04-infrastructure-ec2-instances.png) | Two running EC2 instances in distinct Availability Zones and the original failed instance terminated after automatic replacement. |
| [05-infrastructure-rds-database.png](05-infrastructure-rds-database.png) | PostgreSQL RDS instance in Available state. |

## Monitoring

| Screenshot | Evidence |
|---|---|
| [06-monitoring-cloudwatch-overview.png](06-monitoring-cloudwatch-overview.png) | CloudWatch overview showing the configured alarms. |
| [07-monitoring-dashboard-http-traffic.png](07-monitoring-dashboard-http-traffic.png) | CloudWatch dashboard showing HTTP request and response metrics before the delayed failure metrics became visible. |
| [08-monitoring-application-logs.png](08-monitoring-application-logs.png) | Application log events collected in CloudWatch. |

## Failure and recovery

| Screenshot | Evidence |
|---|---|
| [09-recovery-dashboard-during-failure.png](09-recovery-dashboard-during-failure.png) | Dashboard showing reduced healthy target count and transient ALB server errors. |
| [10-recovery-active-alarms.png](10-recovery-active-alarms.png) | Healthy-target alarm in ALARM state. |
| [11-recovery-alarm-details.png](11-recovery-alarm-details.png) | Healthy-target alarm threshold, evaluation settings and state during the controlled failure. |
| [12-recovery-target-health.png](12-recovery-target-health.png) | Healthy target count recovered from two to one and back to two. |
| [13-recovery-alarms-normal.png](13-recovery-alarms-normal.png) | All three CloudWatch alarms returned to OK. |

## Performance

| Screenshot | Evidence |
|---|---|
| [14-performance-test-results.png](14-performance-test-results.png) | 20 sequential requests and 240 requests with four concurrent workers; all 260 returned HTTP 200. |
| [15-performance-dashboard-after-test.png](15-performance-dashboard-after-test.png) | CloudWatch dashboard after recovery and the performance test, showing request traffic, response time, database connections and two healthy targets. Earlier failure-related errors remain visible in the selected time window. |

## Verification notes

- During the controlled failure, six requests returned HTTP 502 before the unhealthy target was removed from routing. Ten subsequent health-check requests returned HTTP 200. The Auto Scaling Group replaced the failed EC2 instance, restoring two healthy targets.
- The performance test returned HTTP 200 for all 260 requests. Its limited workload does not establish maximum system capacity.
- Some screenshots show AWS resource identifiers, public IP addresses or the account owner’s display name. Review before sharing outside the private assignment repository. Private onboarding and billing screenshots are excluded.
