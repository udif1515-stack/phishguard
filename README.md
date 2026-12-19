# PhishGuard

A rule-based email phishing detector built for the Cloud Monitoring Engineer home assignment. PhishGuard helps users identify suspicious emails by providing an explainable risk score and highlighting potential phishing indicators before they interact with the message. The Python 3.13 scanner is available through a CLI, a Python API and a responsive Flask web interface. The application was deployed and tested on AWS using Terraform, Docker, Gunicorn and PostgreSQL.

![PhishGuard scan result](docs/screenshots/02-application-scan-result.png)

**Deployment status:** verified on AWS on December 19, 2026, then destroyed to avoid continuing costs. The infrastructure can be recreated for the live interview demonstration.

## Features

- Analyze TXT and EML uploads or pasted messages, up to 1 MiB.
- Explain detected indicators, points, risk level, missing checks and processing time.
- Store scan summaries, generic findings and aggregate statistics in shared history.
- Analyze messages locally without following external links or executing attachments.
- Use SQLite for development and shared PostgreSQL for the cloud deployment.

| Indicator | Points |
|---|---:|
| Sender domain impersonation | 25 |
| Executable attachment metadata | 20 |
| Urgent wording | 15 |
| Password request | 15 |
| Displayed link/actual destination mismatch | 10 |
| IP-based URL | 10 |
| Unusual domain extension | 5 |

Each rule contributes at most once. Risk bands: Low 0–15, Medium 16–39, High 40–69, Critical 70–100. This heuristic is not a probability or guarantee of safety. Attachment checks use metadata; sender checks cannot authenticate identities. Unsupported or missing evidence is reported, not silently treated as proof of safety.

## Architecture

```mermaid
flowchart TD
    Client["Trusted demo client"] -->|"HTTP :80"| ALB["Application Load Balancer - spans AZ A and AZ B"]
    subgraph VPC["VPC - two Availability Zones"]
        subgraph Pub["Public subnets - AZ A and AZ B"]
            ALB
            subgraph ASG["Auto Scaling Group - desired capacity: 2"]
                A["EC2 / Docker / Gunicorn - public subnet AZ A"]
                B["EC2 / Docker / Gunicorn - public subnet AZ B"]
            end
            ALB -->|"HTTP :8000"| A
            ALB -->|"HTTP :8000"| B
        end
        subgraph Priv["Private database subnets - AZ A and AZ B"]
            DB["RDS PostgreSQL - one active Single-AZ instance"]
        end
        A -->|"TLS :5432"| DB
        B -->|"TLS :5432"| DB
    end
    ECR["Private ECR"] --> A
    ECR --> B
    SSM["SSM Parameter Store / Systems Manager"] --> A
    SSM --> B
    A -->|"Logs / metrics"| CW["CloudWatch"]
    B -->|"Logs / metrics"| CW
    ALB -.->|"Metrics"| CW
    DB -.->|"Metrics"| CW
```

The Auto Scaling Group maintains two application hosts across separate AZs. Both use the same PostgreSQL database. Security groups restrict inbound access to the trusted demo IP, app traffic from the ALB and database traffic from the application hosts. No inbound SSH or NAT Gateway is configured. The database is Single-AZ to limit cost, so database availability is not redundant.

**Demo access and limitations:** the ALB accepts only trusted IPv4 sources, but uses HTTP rather than HTTPS. The application has no user authentication and everyone with access shares the same scan history. The demo uses synthetic emails only. Production use would require HTTPS, authentication and authorization.

## Run locally

From the project root in PowerShell with Python 3.13 installed. Leave `APP_ENV` and `DATABASE_URL` unset to use local SQLite.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app app init-db
.\.venv\Scripts\python.exe run.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000/). Upload `samples/high_risk.eml` for a 65/100 High result, then `samples/low_risk.txt` for 20/100 Medium. Inspect **Scan history**. The historical sample filename is retained despite the Medium result.

CLI and automated tests:

```powershell
.\.venv\Scripts\python.exe -m app.detector samples\high_risk.eml
.\.venv\Scripts\python.exe -m pytest -q --capture=sys
```

The CLI needs no database or running web server. Tests cover parser, rules, scoring, CLI, HTTP, privacy, history and runtime configuration.

## HTTP API

| Method and endpoint | Purpose |
|---|---|
| `GET /` | Web dashboard |
| `GET /health` | Web-process health only |
| `POST /api/scan` | Scan and commit summary; returns a scan ID |
| `GET /api/history` | Paginated summaries |
| `GET /api/history/<scan_id>` | Generic findings for one scan |
| `GET /api/stats` | Counts by risk level and average scan duration |

```powershell
$body = @{ text = 'Urgent! Enter your password immediately.' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:5000/api/scan' -ContentType 'application/json' -Body $body
```

The scan endpoint accepts exactly one JSON text field or one multipart file field named `file` (TXT/EML). Scan metadata and generic findings commit atomically. The app returns appropriate validation errors or HTTP 503 for storage failures, without exposing database details.

## Deploy to AWS

Prerequisites: AWS CLI credentials using a temporary session, Docker Linux containers, Terraform 1.11+ (below 2.0) and the committed provider lock files. Confirm the account remains on the Free plan, with sufficient credits.

There are two independent Terraform roots with separate local state. Work from each root in turn:

1. **Registry:** set `aws_region` using the example tfvars or `TF_VAR_aws_region`. Run the following inside `terraform/registry`:

   ```powershell
   terraform init -lockfile=readonly
   terraform plan -out registry.tfplan
   terraform apply "registry.tfplan"
   terraform output -raw repository_url
   ```

2. **Image:** build with `docker build --platform linux/amd64 -t phishguard:1.0 .` from the repository root. Authenticate to the ECR registry using temporary AWS credentials, tag and push the image with a unique immutable tag. Record its ECR SHA-256 digest. Follow the [deployment checklist](docs/cloud-verification.md#live-demo-checklist) for details.
3. **Infrastructure:** configure `terraform/infrastructure` using its `terraform.tfvars.example` or environment variables: consistent region, two available AZs, trusted IPv4 /32 source, image digest, EC2 and RDS sizes. Inject a generated URL-safe password (24–128 characters from letters, digits and `._~-`) as `TF_VAR_db_password` through protected runtime configuration. Never place it in tfvars, plans, Git or logs.

   ```powershell
   terraform init -lockfile=readonly
   terraform plan -out infrastructure.tfplan
   terraform apply "infrastructure.tfplan"
   terraform output -raw alb_url
   ```

4. Wait for both ALB targets to become healthy and both hosts to be online in Systems Manager. Use **one** host and SSM Run Command (`AWS-RunShellScript`) to initialize the shared schema:

   ```sh
   docker exec phishguard python -m flask --app app init-db
   ```

5. From the trusted address, check `/api/stats`, then open the ALB URL, scan synthetic messages and inspect history. CloudWatch shows application and infrastructure signals.
6. After the demo, inspect and apply a Terraform destroy plan in the infrastructure root, verify resource removal, then destroy the registry root. This deletes the database without a final snapshot and the ECR image. Do not delete state until removal is verified.

The assignment permits RDS creation ahead of the interview because provisioning takes time.

## Verification highlights

- Local Docker build, non-root identity, two healthy containers and shared PostgreSQL history verified.
- AWS deployed with two healthy ALB targets, RDS persistence, a CloudWatch dashboard, three alarms and instance log streams.
- Controlled application failure: six transient HTTP 502 responses, successful subsequent traffic, automatic EC2 replacement and recovery to two healthy targets.
- Performance bonus: 260 scan requests, all HTTP 200, including 240 requests from four concurrent workers. This limited test is not a capacity benchmark.
- Cleanup: Terraform removed 38 infrastructure resources and two registry resources. AWS CLI checks confirmed the removal of the principal services, project CloudWatch resources and tagged EBS volumes.


## Further documentation

- [Architecture decisions and security tradeoffs](docs/decisions.md)
- [Cloud verification, performance results and demo checklist](docs/cloud-verification.md)
- [Screenshot evidence](docs/screenshots/README.md)
