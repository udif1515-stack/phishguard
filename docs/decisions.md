# Architecture decisions

## Detector and API

The detector uses explicit, deterministic rules rather than an external model or reputation service. Each finding explains its contribution to the score, and synthetic fixtures allow repeatable tests. Offline analysis avoids transmitting email contents, visiting suspicious URLs or executing attachments. Rules are deliberately limited: sender similarity cannot verify SPF/DKIM/DMARC, English phrase checks can miss context or other languages, unusual domain extensions are weak evidence, and filename/MIME metadata cannot establish that a file is malware. The heuristic is not a phishing probability.

Flask serves a small frontend using local HTML, CSS and JavaScript with no CDN or build step. One Python engine supports the CLI and the web API. The API enforces a 1 MiB input limit (2 MiB full HTTP body), accepts only one input source, validates parsing complexity and returns generic errors. The UI renders untrusted fields as text rather than executable HTML and reports unavailable checks. The app does not load remote email resources.

## Data and privacy

SQLAlchemy provides one schema for SQLite in development and PostgreSQL in production. A scan and its generic findings are written in one transaction to the `scans` and `indicators` tables. A uniqueness constraint prevents the same rule from being saved twice per scan.

Store only creation time, input type, score, level, scan duration and predefined findings. No original message, sender, subject, actual link, filename or attachment content is persisted. This protects privacy but limits historical analysis. History is shared and unauthenticated; a production system would need access control and retention policies.

Production requires a PostgreSQL URL; an unavailable database does not trigger a local SQLite fallback. The worker factory does not create tables. An operator initializes the shared schema once through SSM; future schema changes require proper migrations.

## Deployment and availability

The image packages Python 3.13, pinned runtime dependencies and Gunicorn. Docker provides consistent runtime packaging, and ECR supplies a private image registry with immutable tags and retention of the three newest images. The launch template pulls the selected digest. Gunicorn uses two synchronous workers per host by default, with a separate database engine per worker. The container starts with UID/GID 10001, and app files are root-owned. Docker restart policy handles process exit or reboot; an unhealthy Docker status alone does not trigger a restart.

An internet-facing ALB routes traffic across two EC2 instances in two AZs. The ASG is fixed at two desired instances, with ELB health checks and a bootstrap grace period. It replaces unhealthy instances rather than scaling in response to demand. The two-tier health strategy distinguishes `/health` (web process) from database-backed API operations. The real failure test recorded transient errors while routing converged, so the design does not guarantee zero downtime.

Both instances share a private PostgreSQL 16 RDS instance. A Single-AZ db.t4g.micro with encrypted 20 GiB gp3 storage and one day of backups reduces cost, but database failure affects both application instances. The two database subnets allow placement across AZs; they do not create a standby.

## Networking, IAM and secrets

| Decision | Motivation and tradeoff |
|---|---|
| Public EC2 subnets and Internet Gateway | Hosts need HTTPS access to AWS APIs and ECR. Avoids NAT Gateway cost; public IPv4 charges remain. |
| Private RDS subnets with no default internet route | Database stays inaccessible directly from the internet. |
| ALB inbound HTTP from trusted CIDRs only | Demo access is restricted, but HTTP is not encrypted or authenticated. Real use requires HTTPS and authentication. |
| EC2 port 8000 only from the ALB group; RDS 5432 only from EC2 group | Enforces network separation without fixed private IPs. |
| SSM instead of SSH; IMDSv2 required | No inbound SSH or key management, and instance credentials come from a role. SSM operator access must remain restricted. |
| Scoped instance role | ECR pull from the demo repo, access to the exact SSM parameter and writes to the app log group; only API operations requiring wildcard resource scope use it. |
| SSM SecureString and TLS `verify-full` | Store connection configuration encrypted and verify the database hostname and CA. Docker administrators can still read process environments. |

The demo reuses a privileged database owner for schema and app access. A real deployment should separate them. Terraform uses sensitive ephemeral inputs and write-only password/configuration fields to keep those supplied values out of state and saved plans; local state and plan metadata still need protection. Credential rotation requires coordinated updates and replacement of hosts retaining the old URL.

Separate Terraform roots let the image registry exist independently of the app infrastructure. Local backends avoid extra services for a single-operator demo but require protected state/backups. Use the committed provider lock files, keep sensitive variable files untracked and review each plan.

## Monitoring and cost

CloudWatch uses AWS-native service metrics, per-instance sanitized Gunicorn logs retained for three days and three threshold alarms. Logs exclude raw messages, headers, URLs and identities; reduced detail is a privacy tradeoff. No notification actions are configured. CPU metrics are basic monitoring with five-minute resolution, and the dashboard also tracks load balancer requests/errors, target health and database connections/storage.

Small EC2/RDS types, standard burstable CPU credits, no NAT Gateway and prompt destruction keep costs bounded. Resources can consume credits even when idle; the final cost must be confirmed in Billing after reporting updates.

## Optional work and production improvements

The performance bonus was addressed with baseline and concurrent scan tests. No bottleneck was demonstrated under that limited synthetic workload. ElastiCache was not added because database writes must persist and caching mutable history/statistics would introduce invalidation complexity, another failure mode and cost. Reconsider it if measurements show a read bottleneck. The Gmail add-on was omitted to avoid a separate integration and authorization scope when the required web and CLI inputs already work.

Production priorities: HTTPS, authentication and authorization, restricted database role, Multi-AZ RDS if justified, alert delivery, retention policy, audited rotation, durable state handling and representative sustained load testing.

See [observed verification](cloud-verification.md) and [README](../README.md).
