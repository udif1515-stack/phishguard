# PhishGuard Phishing Detector

Cloud Monitoring Engineer home assignment, built incrementally with Python 3.13.

The browser interface, CLI and Python API share one local, rule-based scanner.
The Flask app serves the dashboard, scan endpoint, shared scan history and
statistics. The repository includes a Linux Dockerfile and Gunicorn settings.
Terraform defines the private registry, network and two-host AWS demo.
Container execution remains unverified. No AWS deployment has been performed.

**Shared demo data.** Everyone who can reach the app can read the same history
and submit scans. There is no authentication or per-user isolation. Use synthetic
messages and keep access restricted during development.

| Request | HTTP status | Response |
| --- | --- | --- |
| `GET /` | 200 | Responsive email scanner |
| `GET /health` | 200 | `{"status": "ok"}` |
| `POST /api/scan` | 200 | JSON assessment and committed `scan_id` |
| `GET /api/history` | 200 | Newest summaries first, with bounded pagination |
| `GET /api/history/<scan_id>` | 200 | One saved summary and its generic indicators |
| `GET /api/stats` | 200 | Total scans, counts by risk level and average processing time |

The health check confirms that Flask can respond. Database availability is
reported separately by the scan, history and statistics endpoints.

## Run locally

Use PowerShell from the project root. For a fresh checkout, create the virtual
environment and install the pinned dependencies. For local SQLite, leave
`APP_ENV` and `DATABASE_URL` unset and initialize the schema before starting the web app.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app app init-db
```

The CLI and standalone Python scanner work without a server or database.
Only successful HTTP scans are saved. No Docker installation or AWS
credentials are needed for local use.

## Database configuration

SQLAlchemy lets both environments use one schema and one transaction model.
Each row in `scans` can have zero or more rows in `indicators` linked by
`scan_id`. A unique constraint allows each rule only once per scan. A failed
insert rolls back both the summary and its findings. See the
[database decisions](docs/decisions.md#database-and-scan-history) for tradeoffs.

- **Local development** defaults to the ignored `instance/scans.sqlite3` file. SQLite
  persists across app restarts without running a separate database service.
- **PostgreSQL** uses Psycopg 3. A future RDS deployment should supply
  `DATABASE_URL` to the process through its secret configuration. A placeholder
  URL has the form `postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME?sslmode=verify-full`.
  Use the database host name, configure a trusted CA and URL-encode credentials.
  The `postgresql://` form also selects Psycopg. Do not commit credentials, print
  the connection string or paste secrets into shell history.
- **Production** requires an explicit PostgreSQL URL with a host and database
  name. Missing, blank, malformed or SQLite URLs prevent startup. Connection
  availability is checked when the app uses the database.
- Both environments use the same SQLAlchemy models and repository. An invalid
  or unavailable configured database never triggers a SQLite fallback.
- **Before accepting scans**, provision the shared database and run the
  same `init-db` command once with schema creation privileges. The AWS demo
  uses [one SSM target](#future-deployment-and-cleanup-order). It creates
  missing tables and their indexes and preserves existing data. Repeating it
  sequentially is safe. It does not migrate existing columns or constraints.
  Plan versioned migrations before changing a deployed schema.

## Production runtime

The Windows workflow uses `run.py` and Flask's development server on
`127.0.0.1:5000`. The Linux image packages Python 3.13, the application and
its runtime dependencies. A container is a running instance of that image.
Gunicorn starts two worker processes by default. Each calls `app:create_app()`
and handles requests with its own database engine. Workers never initialize
the schema. The container runs as the unprivileged user `phishguard` (UID and
GID 10001), with application files owned by root.

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `APP_ENV` | `development` locally, `production` in the image | Select database policy. Unknown values fail startup. |
| `DATABASE_URL` | Unset | Supply a PostgreSQL URL at runtime for the initializer and production workers. |
| `GUNICORN_WORKERS` | `2` | Positive number of Gunicorn worker processes. |
| `PORT` | `8000` | Gunicorn listens on `0.0.0.0` at this port. The health probe uses the same port on loopback. |

Use an unprivileged port, typically 1024–65535. `EXPOSE 8000` documents the
default container port. Publish a host port explicitly when running locally.
The Docker probe requests `GET /health` every 30 seconds and expects HTTP 200.
It checks the web process only. Use `/api/stats` to check database access.

Gunicorn writes access summaries to stdout and errors to stderr. Access
summaries contain the time, worker PID, HTTP status, response byte count
and elapsed microseconds. Keep sensitive values out of URLs, command
arguments, Docker build arguments and logs. Supply credentials through
protected runtime configuration. The image contains no database URL.

### Docker verification on a future Linux-container host

These PowerShell commands are for later verification. Docker is unavailable
on the development laptop. Run from the repository root on a Docker-enabled
host using a disposable PostgreSQL database accessible from the container.
The unauthenticated demo should remain on loopback.

**1. Build the image and check the runtime identity.** The last two commands
are negative tests. Both should terminate with a nonzero exit status.

```powershell
docker build --pull -t phishguard:step6 .
docker run --rm phishguard:step6 python -c "import os; print(os.getuid()); assert os.getuid() == 10001"
docker run --rm phishguard:step6
docker run --rm --env DATABASE_URL=sqlite:///:memory: phishguard:step6
```

**2. Prepare the schema once.** Have the host's secret configuration set
`DATABASE_URL` for the test database. Passing the variable by name avoids
putting its value on the command line. Restrict access to the Docker daemon
because container environment variables are visible to its operators.
If the URL requires a private CA, make its certificate available at the
configured path using a read-only mount on every database-using command.

```powershell
if ([string]::IsNullOrWhiteSpace($env:DATABASE_URL)) { throw 'Set DATABASE_URL for the test database first.' }
docker run --rm --env DATABASE_URL phishguard:step6 python -m flask --app app init-db
if ($LASTEXITCODE -ne 0) { throw 'Schema initialization failed.' }
```

**3. Start Gunicorn and exercise the API.** Allow time for the first health
probe before inspecting the container. Expect `healthy`, a successful scan
with an ID, and a matching history entry. Use only synthetic input.

```powershell
docker run --rm -d --name phishguard-check --env DATABASE_URL -p 127.0.0.1:8000:8000 phishguard:step6
Start-Sleep -Seconds 35
docker inspect --format '{{.State.Health.Status}}' phishguard-check
$base = 'http://127.0.0.1:8000'
Invoke-RestMethod "$base/health"
$body = @{ text = 'Urgent! Enter your password. Synthetic verification message.' } | ConvertTo-Json
$scan = Invoke-RestMethod -Method Post -Uri "$base/api/scan" -ContentType 'application/json' -Body $body
Invoke-RestMethod "$base/api/history/$($scan.scan_id)"
Invoke-RestMethod "$base/api/stats"
```

Open `http://127.0.0.1:8000/` in a browser and verify the dashboard and
static assets. Check the logs for two worker starts and access summaries
without message text or secrets, then stop the container.

```powershell
docker logs phishguard-check
docker stop --time 35 phishguard-check
```

**4. Verify overrides and persistence.** Expect three workers, a healthy
probe on the new port, and the previous scan after replacing the container.

```powershell
docker run --rm -d --name phishguard-alt --env DATABASE_URL --env PORT=8101 --env GUNICORN_WORKERS=3 -p 127.0.0.1:8101:8101 phishguard:step6
Start-Sleep -Seconds 35
docker inspect --format '{{.State.Health.Status}}' phishguard-alt
Invoke-RestMethod "http://127.0.0.1:8101/api/history/$($scan.scan_id)"
docker logs phishguard-alt
docker stop --time 35 phishguard-alt
```

See [runtime decisions](docs/decisions.md#production-runtime) for tradeoffs
and remaining verification work.

## Terraform foundation

Two independent Terraform roots define the demo. Infrastructure
as Code records desired resources in reviewable files. The AWS provider is
the plugin that translates the resource definitions into service operations
during a future deployment. Each root has its own provider lock file and
local state. State connects resource addresses in code to actual cloud IDs.

| Root | Defined resources | Local state on deployment |
| --- | --- | --- |
| [registry](terraform/registry/) | Private Amazon ECR repository and image retention policy | `terraform/registry/registry.tfstate` |
| [infrastructure](terraform/infrastructure/) | Network, ALB, two EC2 hosts in an ASG, instance role, SSM SecureString and private RDS | `terraform/infrastructure/infrastructure.tfstate` |

The registry exposes `repository_url`. The infrastructure outputs include
network IDs, `alb_url`, `asg_name`, `target_group_arn` and `rds_endpoint`
(host and port only). The roots do not read each other's state. The
infrastructure root also defines a CloudWatch dashboard, log group and alarms.

### Inputs and network

Use Terraform `>= 1.11.0, < 2.0.0` for both roots with the HashiCorp AWS provider
`~> 6.0`. Preserve both `.terraform.lock.hcl` files. For a future deployment,
copy each root's `terraform.tfvars.example` to `terraform.tfvars` in that
directory. Replace the illustrative values before use.

- Set `aws_region` consistently in both roots. Check that the account can
  use the Region and two distinct standard `availability_zones` specified
  in the infrastructure root. Keep the zone order stable because it sets
  subnet address ranges. Confirm that `10.42.0.0/16` is suitable.
- Set `trusted_demo_cidrs` to the smallest trusted IPv4 source ranges,
  preferably individual public `/32` addresses. The example uses a reserved
  documentation address. There is no default allowlist. Empty lists,
  IPv6 and `/0` are rejected.
- Each zone gets one public subnet with a route to the Internet Gateway
  and one private database subnet with only VPC-local routing. The
  application hosts use public IPv4 for outbound HTTPS to avoid a NAT Gateway.
  There are no VPC endpoints or inbound SSH rules.
- The permitted inbound path is trusted clients → HTTP 80 on the ALB group
  → TCP 8000 on the EC2 group → PostgreSQL 5432 on the RDS group.
  See [network decisions](docs/decisions.md#terraform-foundation) for each
  inbound and outbound rule.

**Restricted synthetic-email demo only.** HTTP is unencrypted. An IP
allowlist does not provide TLS or user authentication. Never submit real
email, credentials or personal data to this deployment.

### Check the configuration without deploying

Run these PowerShell commands from the project root using an available
Terraform CLI. For the project-local copy, replace `terraform` at the start
of each line with `.\.venv\terraform-tools\terraform.exe`. Backend-disabled
initialization downloads the required provider from HashiCorp. The remaining
checks use local files and the provider schema. No AWS credentials or
variable files are needed for these checks.

```powershell
terraform -chdir=terraform/registry fmt -check -diff
terraform -chdir=terraform/registry init -backend=false -lockfile=readonly
terraform -chdir=terraform/registry validate
terraform -chdir=terraform/infrastructure fmt -check -diff
terraform -chdir=terraform/infrastructure init -backend=false -lockfile=readonly
terraform -chdir=terraform/infrastructure validate
```

Validation cannot verify account permissions, actual zones, quotas, costs,
network reachability or cloud service acceptance. Before a later authorized
deployment, initialize each root normally to enable its local backend.
Protect local state and backups, keep a single operator per root, and keep
credentials out of configuration. Use `*.tfplan` or the root's ignored
`plans/` directory for any future saved plans. Arbitrary filenames may
escape Git ignore rules.

### Future deployment and cleanup order

If you have an earlier deployment, review the resource name changes before
applying this configuration. Renamed AWS resources can require replacement,
including the ECR repository and RDS instance. Preserve needed images and
database data before migrating.

1. After deployment approval, provision the registry. Build and verify a
   Linux `amd64` image, publish it under a unique tag and set `image_digest`
   to its ECR `sha256:…` digest. Keep it among the three newest images.
2. Review the Region, zones, trusted sources and availability of `t3.micro`
   and `db.t4g.micro` or override the two size inputs. Have a secret manager
   inject `TF_VAR_db_password` into the Terraform process for each operation.
   Generate 24–128 random characters from letters, numbers and `._~-`.
   Keep it out of files, shell history, command arguments and debug logs.
3. Deploy the infrastructure root. Check that both ASG instances are online
   in Systems Manager and healthy in the target group. Bootstrap starts
   Gunicorn without creating tables. A healthy `/health` response does not
   confirm that the database is ready. Hold demo traffic until step 4 succeeds.
4. In **Systems Manager → Run Command**, choose **AWS-RunShellScript**.
   Manually select **one instance ID** from `asg_name`. Run this command
   once for a new database and wait for success before allowing scans.

   ```sh
   docker exec phishguard python -m flask --app app init-db
   ```

5. From a trusted address, check `/api/stats` at `alb_url`. Submit a synthetic
   scan and confirm shared history. Verify replacement, TLS and restart
   behavior before relying on the deployment.
6. For cleanup, confirm account, Region and state. Preserve required data
   first. Remove infrastructure, verify removal, then remove the registry.
   **Cleanup discards the database without a final snapshot and deletes
   remaining images.** Keep state until removal is verified.

The demo uses a privileged database owner for both setup and runtime.
Protect host, Docker, Run Command and state access accordingly. See
[deployment decisions](docs/decisions.md#application-infrastructure) for
credential rotation, restart behavior and limitations.

### CloudWatch monitoring

In the deployment Region, open the `phishguard-demo-<region>` dashboard and
the `/phishguard-demo/application` log group. Gunicorn stdout and stderr reach
a stream named for each EC2 instance ID and expire after three days.
Bootstrap failures before the container starts are recorded in
`/var/log/cloud-init-output.log` on the host. Inspect it through SSM.

| Signal | Period and statistics |
| --- | --- |
| EC2 CPU and status checks | Five-minute average and maximum CPU, one-minute maximum `StatusCheckFailed`, grouped by ASG |
| ALB health | One-minute minimum healthy and maximum unhealthy target counts |
| ALB traffic and errors | One-minute sums of requests, target 2XX, 4XX and 5XX responses, and ALB 5XX responses |
| ALB target latency | One-minute p95 `TargetResponseTime` in seconds |
| RDS | One-minute average CPU, maximum connections and minimum free storage in bytes |

| Alarm | Trigger | Missing data |
| --- | --- | --- |
| `phishguard-demo-healthy-targets` | Fewer than two healthy targets in two of three one-minute periods | Breaching |
| `phishguard-demo-ec2-cpu` | Average ASG CPU at least 80% for three consecutive five-minute periods | Missing |
| `phishguard-demo-server-errors` | At least five combined target and ALB 5XX responses in two of three one-minute periods | Non-breaching |

Alarms appear in CloudWatch and have no notification actions. Use the
following signals together during triage.

- **EC2.** A failed status check points to the instance or underlying host.
  Check the ASG activity history and individual instance status checks.
- **Application.** Target 5XX responses or a failed `/health` with passing
  EC2 status checks point to the container or application path. Check the
  target health reason, Gunicorn stream and host bootstrap log.
- **Load balancer.** ALB 5XX responses originate at the ALB. Check target
  registration, reachability and response time, then compare target 5XX.
  Target 4XX responses can indicate rejected client requests.
- **Database.** If `/health` passes while `/api/stats` returns 503, check RDS
  status, CPU, connections, storage and the application's storage errors.
  Also check database routing, TLS and whether the schema was initialized.

**Failure simulation after deployment.** During a demo maintenance window,
confirm both targets are healthy and both instance streams contain request
logs from synthetic traffic. Through SSM Run Command, run
`docker stop phishguard` on one instance. Watch target health and the
healthy-target alarm over several minutes. If the ASG has begun replacing
the host, let the replacement finish. Otherwise run `docker start phishguard`
on the same host. Confirm both targets recover, the alarm returns to OK
and any replacement writes to a new stream. The ASG can recover quickly
enough to prevent a brief failure from meeting the alarm threshold.

## Scan in the browser

Start the development server from the project root.

```powershell
.\.venv\Scripts\python.exe run.py
```

Open [PhishGuard](http://127.0.0.1:5000/) in a modern browser
with JavaScript enabled. No frontend build or CDN is required.

1. In **Upload file**, drop one TXT or EML file into the box or use **Browse files**.
   Check the filename and size. EML usually provides more information for
   attachment and link checks.
2. Alternatively, choose **Paste email** and enter the message. Include the
   sender and subject if available. The counter shows characters, while the
   1 MiB limit counts UTF-8 bytes. Multibyte characters take more than one byte.
3. Choose **Scan email**. Only the active source is sent to the Flask app.
   Submission and editing are disabled during the request.
4. Review the score, risk band, duration, every matching rule and its points.
   Scroll through performed checks, unavailable checks and their reasons.
   Parsing warnings appear when the scanner reports them.
5. **Clear** removes both input drafts and resets the report. Switching modes
   keeps the drafts in page memory and hides the previous report. Clear leaves
   committed history intact. The browser does not save messages in storage.
6. Choose **Scan history** to see the latest results and aggregate statistics.
   Expand a row to load its generic findings. Timestamps are displayed in your
   local time zone. **Refresh** returns to the newest page.

Try `samples/low_risk.txt` to see **20/100 Medium**. Its original name is
unchanged. The current weights award 15 for urgent wording and 5 for an unusual
domain extension. A Low score can also include findings. For example,
`samples/password_request.txt` scores 15 Low and still shows the password request.
The score is a heuristic. A low score cannot establish safety or give a phishing probability.

The engine status reflects the [health check](http://127.0.0.1:5000/health)
at page load and is updated after scan success or a connection failure.
Press Ctrl+C in the terminal to stop Flask.

## Scan from the CLI

Pass a local TXT or EML file to the CLI.

```powershell
.\.venv\Scripts\python.exe -m app.detector samples\high_risk.eml
.\.venv\Scripts\python.exe -m app.detector samples\legitimate.txt
```

The first sample produces the following summary, followed by the measured processing time.

```text
Risk: 65/100 (High)
Heuristic risk assessment. The score does not measure probability or establish safety.
Detected indicators:
  +25 Sender domain impersonation [Sender] - The From domain resembles acme.example but is outside it.
  +15 Urgent wording [Content] - The message uses time pressure or urgent language.
  +15 Password request [Content] - The message asks for a password.
  +10 Link destination mismatch [URL] - A link displays a different host from its destination.
```

### Final scoring

| Rule | Points | Rationale |
| --- | ---: | --- |
| Sender domain impersonation | 25 | Imitation of a trusted identity carries the most weight. |
| Executable attachment | 20 | File metadata can signal potentially runnable code. |
| Urgent wording | 15 | Pressure can discourage verification. |
| Password request | 15 | A direct request can expose credentials. |
| Link destination mismatch | 10 | Displayed and actual hosts can differ for deceptive or legitimate reasons. |
| IP-based URL | 10 | A literal IP removes the familiar domain cue. |
| Unusual domain extension | 5 | The extension alone provides weak evidence. |
| **Maximum** | **100** | Each rule contributes at most once per email. |

**Low** is 0–15, **Medium** is 16–39,
**High** is 40–69 and **Critical** is 70–100. A zero can mean there was
little to inspect. Read the unavailable checks and warnings alongside the score.
See [the rule weights and limitations](docs/decisions.md#scoring-decisions).

### Pasted text and configuration

Use the Python API for pasted text. TXT and pasted messages may start with
consecutive From, Subject, To, Date, Cc or Reply-To header lines. The rest
is treated as text or an HTML fragment. Use EML for MIME parts and attachments.

```python
from app.detector import Config, scan_email, scan_file

settings = Config(legitimate_domains=("acme.example",), unusual_tlds=("invalid",))
result = scan_email("From: desk@acme.example\n\nThe meeting is at noon.", config=settings)
print(result["checks_unavailable"])
print(scan_file("samples/attachment.eml", config=settings)["risk_score"])
```

`scan_email(raw_bytes, format="eml")` accepts a raw EML message. Both entry
points return a dictionary with `risk_score`, `risk_level`, `assessment`,
`indicators`, `checks_performed`, `checks_unavailable`, `warnings` and
`duration_ms`. Each indicator includes a rule name, category, awarded points
and explanation. The timer covers parsing and analysis, excluding file I/O.
Use `parse_email` separately to inspect extracted fields. Treat the returned
HTML, filenames and other message data as untrusted.

The parser accepts up to 1 MiB and enforces [complexity limits](docs/decisions.md#input-handling).
Rejected input raises `ScanError`. The CLI prints an error and exits with code 2
for rejected or unreadable files.

### Synthetic examples

| File in `samples/` | Expected result | Primary case |
| --- | --- | --- |
| `legitimate.txt` | 0 Low | Legitimate subdomain |
| `low_risk.txt` | 20 Medium | Original filename retained. Urgency and an unusual extension now total 20. |
| `impersonation.txt` | 25 Medium | One-character sender substitution |
| `password_request.txt` | 15 Low | Explicit password request |
| `ip_url.txt` | 10 Low | Two IP hosts score once |
| `link_mismatch.eml` | 10 Low | Different displayed and destination hosts |
| `attachment.eml` | 20 Medium | Harmless text with a simulated executable filename |
| `high_risk.eml` | 65 High | Four rules across a multipart email |

The examples use reserved names and documentation addresses. The scanner
does not follow links, render HTML, run attachments or transmit messages.

## Flask scan API

The application factory registers a Flask Blueprint, a group of routes and
handlers that share a URL prefix. The [API module](app/api.py) handles HTTP
validation and responses under `/api`. The detector owns parsing and scoring.

### Requests

Send exactly one source to `POST /api/scan`. Use a JSON object with one string
field named `text`, or a multipart form with one file named `file` and a
`.txt` or `.eml` filename. Extensions are case-insensitive. Omit query parameters,
additional fields and duplicate keys. Keep message content out of URLs.

With the server running, try these independent requests in a second PowerShell window.

```powershell
$uri = 'http://127.0.0.1:5000/api/scan'
$body = @{ text = 'Urgent! Enter your password immediately.' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri $uri -ContentType 'application/json' -Body $body
curl.exe -F "file=@samples/impersonation.txt" $uri
curl.exe -F "file=@samples/high_risk.eml" $uri
```

The three requests score 30 Medium, 25 Medium and 65 High respectively.
The message limit is **1 MiB** of file bytes or UTF-8 encoded text. The
complete HTTP body must fit within **2 MiB**, including JSON escapes or
multipart boundaries. Uploads stay in memory for the request. The app saves
only scan metadata and predefined findings. It excludes message bodies,
subjects, sender addresses, filenames, actual URLs, attachments and live
explanations from storage.

### Responses

An HTTP 200 response includes all Python scan fields plus a unique `scan_id`
after the transaction commits. The ID and duration below are illustrative.

```json
{
  "scan_id": 1,
  "risk_score": 30,
  "risk_level": "Medium",
  "assessment": "Heuristic risk assessment. The score does not measure probability or establish safety.",
  "indicators": [
    {"rule": "Urgent wording", "category": "Content", "points": 15, "explanation": "The message uses time pressure or urgent language."},
    {"rule": "Password request", "category": "Content", "points": 15, "explanation": "The message asks for a password."}
  ],
  "checks_performed": ["Urgent wording", "Password request", "IP-based URL", "Unusual domain extension"],
  "checks_unavailable": {
    "Executable attachment": "No complete MIME attachment metadata.",
    "Sender domain impersonation": "No usable sender domain.",
    "Link destination mismatch": "No HTML link markup."
  },
  "warnings": [],
  "duration_ms": 1.23
}
```

Recoverable parsing issues appear in `warnings`. An unavailable check has
a reason and contributes zero points. Failed requests return a JSON error
without a score, for example `{"error":{"code":"empty_message","message":"The message cannot be empty."}}`.

| HTTP status | Error codes | Meaning |
| --- | --- | --- |
| 400 | `invalid_request`, `empty_message` | Missing, duplicate, mixed, empty or incorrectly formatted input |
| 405 | `method_not_allowed` | Wrong method for the scan route |
| 413 | `message_too_large`, `request_too_large` | Message, HTTP body or form parsing limit exceeded |
| 415 | `unsupported_file_type`, `unsupported_media_type` | Unsupported filename extension or request content type |
| 422 | `invalid_message` | Unusable message, missing EML headers, null bytes or excessive parsing complexity |
| 500 | `scan_failed` | Unexpected processing error with details withheld |
| 503 | `save_failed`, `history_unavailable` | The save could not be confirmed or history could not be read |

## History and statistics API

```powershell
$api = 'http://127.0.0.1:5000/api'
$history = Invoke-RestMethod "$api/history?page=1&per_page=10"
$history.scans
if ($history.scans.Count) {
    Invoke-RestMethod "$api/history/$($history.scans[0].id)"
}
Invoke-RestMethod "$api/stats"
```

- The list returns `page`, `per_page`, `total` and `scans`. Page defaults to
  1 (maximum 1,000,000). Page size defaults to 10 (maximum 50). Invalid or
  repeated parameters return HTTP 400. Pages beyond the last return an empty list.
- Each summary contains `id`, UTC `created_at`, `input_type` (TXT, EML or Text),
  `risk_score`, `risk_level` and `processing_time_ms`. The detail endpoint adds
  `indicators` containing `rule_id`, `rule`, `category`, `description` and `points`.
  An unknown scan returns HTTP 404.
- Statistics cover every saved scan. The response includes `total_scans`,
  `risk_counts` for Low, Medium, High and Critical, and
  `average_processing_time_ms`. The average is null before the first scan.
  Durations exclude upload, database and network time.
- Each scan and its findings commit as one transaction. On a storage error the
  API returns HTTP 503 without a scan ID or database details. If the response
  was lost, check history before submitting again. Another submission creates
  a separate scan.

## Run tests

Run the full suite from the project root. The route and asset tests use Flask's
test client. They do not run JavaScript or require a browser.
Database tests use isolated SQLite files under `instance/tests/`. Offline
PostgreSQL tests load the driver, compile the schema and intercept connection
attempts. Runtime tests load the Python settings and simulate health responses.
They do not start Gunicorn or Docker. Live PostgreSQL, RDS, TLS and
multi-instance behavior remain unverified.

```powershell
.\.venv\Scripts\python.exe -m pytest -q --capture=sys
```

For a browser check, upload `samples/high_risk.eml` and verify 65 High with
four indicators. Then paste `Urgent! Enter your password immediately.` and
verify 30 Medium with two indicators. Check that **Clear** removes the result
and that both panels stack when the viewport narrows.

## Project files

| File | Purpose |
| --- | --- |
| `app/__init__.py` | Defines the application factory, request limits, homepage, health check and Blueprint registration. |
| `app/api.py` | Validates requests, keeps uploads in memory and returns JSON responses. |
| `app/database.py` | Configures the SQLAlchemy engine and registers the repeatable schema initializer. |
| `app/models.py` | Defines the scan and indicator tables, constraints and relationships. |
| `app/repository.py` | Saves approved fields atomically and queries history, details and statistics. |
| `app/detector/__init__.py` | Exposes the scanner, parser, configuration and input error type. |
| `app/detector/__main__.py` | Handles CLI arguments and prints the summary. |
| `app/detector/engine.py` | Reads bounded files, orchestrates checks and measures duration. |
| `app/detector/models.py` | Defines message fields, configuration, rule weights and check outcomes. |
| `app/detector/email_parser.py` | Extracts headers, bodies, links and attachment metadata. |
| `app/detector/attachment_analyzer.py` | Checks filename suffixes and declared MIME types. |
| `app/detector/sender_analyzer.py` | Compares the sender with configured legitimate domains. |
| `app/detector/content_analyzer.py` | Checks English password requests and pressure phrases. |
| `app/detector/url_analyzer.py` | Compares link hosts and checks IP literals and unusual TLDs. |
| `app/detector/scoring.py` | Deduplicates findings, totals points and assigns the risk band. |
| `app/templates/index.html` | Defines the two input modes, results, score gauge and help dialog. |
| `app/static/scanner.css` | Styles the responsive dashboard, keyboard focus and risk bands. |
| `app/static/scanner.js` | Validates the active input, calls Flask and displays the returned findings safely. |
| `app/static/history.js`, `app/static/history.css` | Display statistics, paginated summaries and expandable findings. |
| `app/static/phishguard.svg`, `app/static/radar.svg` | Provide the local project mark and awaiting-scan illustration. |
| `tests/__init__.py` | Makes the tests a package so both pytest entry points can import the app. |
| `tests/test_endpoints.py` | Checks each route's status and response content. |
| `tests/test_frontend.py` | Checks the dashboard contract, initial state, local assets and unsafe DOM or storage patterns. |
| `tests/conftest.py`, `tests/test_api.py` | Provide the shared Flask client and verify API results, limits, errors and privacy. |
| `tests/test_parser.py`, `tests/test_analyzers.py` | Test extraction, limits, detection rules and false positives. |
| `tests/test_scoring.py`, `tests/test_cli.py` | Test scoring boundaries, samples, repeated matches and CLI behavior. |
| `samples/` | Contains the eight synthetic messages listed above. |
| `AGENTS.md` | Records permanent workspace boundaries and message handling rules. |
| `terraform/registry/` | Defines the private ECR repository, retention policy and URL output. |
| `terraform/infrastructure/` | Defines networking, load balancing, EC2 bootstrap and ASG, IAM, RDS, encrypted configuration and outputs. |
| Both roots' `providers.tf`, `variables.tf`, `terraform.tfvars.example`, `.terraform.lock.hcl` | Specify local state, versions, tags, inputs, examples and provider checksums. |
| `run.py` | Creates the Flask app and starts the local development server. |
| `Dockerfile`, `.dockerignore` | Define the non-root Linux image and allowlist of runtime files. |
| `gunicorn.conf.py` | Configures the production listener, workers and restricted logs. |
| `healthcheck.py` | Probes the container's local Flask health endpoint. |
| `tests/test_history.py` | Tests persistence, rollback, privacy, pagination, statistics and offline PostgreSQL configuration. |
| `tests/test_runtime.py` | Tests configuration, log filtering and health probe behavior offline. |
| `requirements-runtime.txt` | Pins Flask, SQLAlchemy, Psycopg, Gunicorn and supporting packages. |
| `requirements.txt` | Includes the runtime pins and adds pytest for development. |
| `.gitignore` | Excludes local environments, caches, credentials, database files and Terraform working data. |
| `README.md` | Documents the current scope, setup, tests and file layout. |
| [`docs/decisions.md`](docs/decisions.md) | Explains scanner decisions and future deployment tradeoffs. |

Python generates `.venv/` locally to isolate the interpreter and installed packages.
