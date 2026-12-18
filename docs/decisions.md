# Architecture decisions

## Current scope

The local Python 3.13 application uses a Flask factory so each test can create a
fresh app. Flask serves the PhishGuard dashboard, a process health check,
the scan API and shared history. The browser calls the same detector as the
CLI through the HTTP API. A Dockerfile and Gunicorn configuration define the
Linux runtime. Terraform defines a private registry, network and AWS
application infrastructure. Container verification and deployment remain future work.

## HTTP boundary and Blueprint

A Flask Blueprint groups route definitions and related handlers for registration
on an application. The factory registers the scan Blueprint under `/api` on
each app it creates. This keeps HTTP input validation and error handling out of
the scoring code and allows the existing homepage and `GET /health` to stay
independent. A routing error such as a wrong method can occur before Flask
selects the Blueprint, so the HTTP error handler also covers the API prefix
at the app level.

`POST /api/scan` accepts exactly one source. For example, send
`{"text":"Enter your password."}` with `application/json` for a 15 Low result,
or upload `samples/high_risk.eml` as multipart field `file` for 65 High.
The [README](../README.md#flask-scan-api) includes executable examples and the
complete response contract.

- JSON text goes to `scan_email()`. For an upload, `scan_file()` receives a
  stream and uses the filename only to choose the TXT or EML parser. It
  never opens a client-supplied path. File extensions select a format and
  cannot prove the actual file type.
- The 1 MiB message limit counts actual file bytes or UTF-8 encoded text.
  Flask caps the full request body at 2 MiB for encoding overhead and limits
  multipart parsing to eight parts. The route accepts only one file and no
  extra fields. Heavily escaped JSON can hit the HTTP cap first.
- A request-specific in-memory file stream avoids temporary file spooling.
  This costs memory per concurrent request. The app saves only the limited
  history described below and excludes submitted text, filenames and raw exception details from
  application logs and responses. Clients should keep sensitive data out
  of URLs because web servers can record request paths.
- HTTP 200 returns a committed scan ID, score, band, assessment, indicators with points,
  performed and unavailable checks, warnings and duration. All failures use
  a JSON error object containing a code and message. The API distinguishes
  invalid input (400), wrong method (405), size limits (413), unsupported
  formats (415), unprocessable messages (422), unexpected failures (500)
  and database failures (503).

## Database and scan history

### One data model for two environments

SQLAlchemy 2 provides typed tables, parameterized queries, transaction
management and a common repository for SQLite and PostgreSQL. This keeps
SQL dialect details out of the detector and Flask routes. The added mapping
layer and connection pool require explicit configuration and testing.

In development with `DATABASE_URL` unset, the app opens SQLite at
`instance/scans.sqlite3`.
The ignored file is convenient for one local deployment. SQLite serializes
writes, and separate hosts with separate files would see different histories.
The AWS configuration points both instances at the same
RDS PostgreSQL database using `DATABASE_URL` and the Psycopg 3 driver.
An explicit database configuration never falls back to local storage.
Configuration errors fail startup. A connection outage can surface on first
database use because the engine connects lazily. The process health check
remains independent.

### Schema and transactions

Each row in `scans` represents one successful HTTP submission. Its database
ID identifies zero or more rows in `indicators` through `scan_id`. This
one-to-many relationship allows a scan with no findings and avoids repeating
scan metadata for every match. SQLite foreign keys are enabled on every
connection. A unique constraint on `(scan_id, rule_id)` prevents duplicate
awards and supports lookups by scan. Checks constrain input types, scores,
levels, durations and points.

The repository opens a short SQLAlchemy session after detection. In one
transaction it inserts the parent and all related findings. Flushing obtains
the generated ID. The API returns it only after commit succeeds. If an insert
fails, the transaction rolls back. If a connection fails during commit the
outcome may be unknown, so the API returns 503 with no saved ID. Check history
before resubmitting. Retrying a request can create a second scan.

The composite index on `(created_at, id)` supports newest-first ordering with
an ID tie-breaker. The API returns UTC timestamps with a Z suffix. SQLite
returns naive timestamps, so the repository restores UTC on read. PostgreSQL
uses timezone-aware timestamps. Bounded offset pagination is simple for a
demo, but new scans can shift rows between pages. Summary queries exclude
indicator details. The UI fetches them when a row opens. The statistics
query aggregates the entire table, and an empty table has no average duration.
Statistics and pages are separate reads and can differ briefly during writes.

### Data minimization and shared access

The repository selects fixed fields rather than serializing an analysis
response. It stores the UTC creation time, input kind, score, level and
detector duration. A recognized rule selects a predefined identifier,
category, generic description and point value. Live explanations, parser
warnings, check details and raw messages are excluded. This prevents email
subjects, senders, links, filenames, credentials and attachment contents from
entering history. It also means a historical record cannot reconstruct the
original message or explain every unavailable check.

History and statistics are shared demo data without authentication. Even
generic timestamps and findings can reveal activity. Before exposing this
service beyond a trusted demo, define authentication, authorization, access
boundaries and a retention policy. No automatic expiry is implemented. Keep
database credentials in runtime secret configuration, disable SQL parameter
logging and avoid printing connection strings or raw database exceptions.

### Initialization and verification

Run `python -m flask --app app init-db` using the project environment and
the intended database configuration. SQLAlchemy creates absent tables and
their indexes without dropping rows. Run it once as a coordinated deployment
step before accepting scans. The application factory does not run
schema creation for each worker. Existing schemas need explicit migrations
when columns, constraints or stored rule identifiers change.

Local tests create isolated SQLite databases inside `instance/tests/`. They
exercise real commits, rollback on an indicator failure, repeated initialization
and persistence across app restarts. Offline PostgreSQL checks select the
Psycopg dialect, compile table definitions and simulate a connection failure
without contacting a server. PostgreSQL execution, TLS, permissions, concurrent
writes, connection limits and RDS failover still need live deployment testing.

## Why static rules

The assignment specifies seven signals and fixed weights. Explicit checks make
each award reproducible and easy to explain. They run locally without sending
email to a model provider, collecting training data or operating a model.
An AI system might recognize more varied wording, but would require evaluation
data, privacy controls and monitoring for changes in behavior. This project
has synthetic tests only. They verify expected behavior on those cases and
cannot estimate real-world detection rates.

## Input handling

The scanner uses a bounded parser to produce a
`ParsedEmail`. Four analyzers inspect attachments, sender, content and URLs.
The scorer groups their outcomes by rule and returns one explanation per
matched rule. The HTTP layer adds no detection rules.

- TXT and pasted text use UTF-8 replacement decoding and optional leading
  headers. EML uses Python's `email` library. Both plain text and HTML
  alternatives contribute evidence. An unfamiliar body charset can fall back
  to UTF-8 and produce a warning.
- `HTMLParser` extracts readable text and anchor destinations without rendering
  the markup. URLs are parsed locally. No DNS, redirect resolution or reputation
  service is used. Attachment contents are excluded from body analysis.
- The byte limit is 1 MiB. The parser permits at most 64 MIME parts including
  the root and nested messages. It checks for up to 512 header-like fields,
  each up to 4,096 bytes including folded lines. This conservative check can
  count body lines that look like headers.
- HTML is limited to 2,000 opening angle brackets. Up to 250 URL occurrences
  and anchor destinations are accepted before deduplication, each up to 2,048
  characters. Exceeding a limit stops the scan without returning a partial score.
  These limits reduce resource use but cannot guarantee a fixed processing time.

### Missing evidence

A performed check without an indicator found no match in the available data.
An unavailable check has a recorded reason and awards no points. For example,
pasted plain text generally lacks MIME attachment metadata and HTML destinations.
A missing or ambiguous From address prevents sender comparison. A subject alone
may still contain a password request, pressure phrase or URL. Malformed MIME
can produce a warning and leave the attachment check incomplete.

The score keeps the same 100-point scale when evidence is missing. The low-level
`scan_email("")` call reports all seven checks unavailable. The HTTP API rejects
blank input and messages with no usable checks. EML requires at least one header.
Use TXT or JSON for a bare body. Recoverable damage can still yield a result
with warnings. Review coverage and warnings before interpreting it.

## Scoring decisions

The [Rule enum](../app/detector/models.py) is the single runtime source of
the approved weights. The CLI and Flask API both use the same scorer. The
weights total 100 and reflect relative concern without statistical calibration.
Repeated findings, including matching text in both MIME alternatives, contribute
only once per rule.

| Rule | Points | What triggers it and why it carries this weight | Where it can be wrong |
| --- | ---: | --- | --- |
| Sender domain impersonation | 25 | A one-character edit, adjacent swap or trusted domain followed by extra DNS labels can imitate a specific trusted identity. This targeted signal carries the most weight. | Unrelated names can be close. Multiple edits, convincing display names and compromised legitimate accounts can evade the check. |
| Executable attachment | 20 | A runnable suffix, including the final suffix of a double extension, or an executable MIME type suggests potential code execution. Metadata alone leaves uncertainty. | Legitimate tools can match. Renamed files, incorrect MIME types and archive contents can hide executables. |
| Urgent wording | 15 | Deadlines and threats can pressure the recipient to skip verification. This behavioral signal gains significance alongside other findings. | Real deadlines can match. Subtle pressure and other languages can be missed. |
| Password request | 15 | Asking the recipient to disclose or enter a password directly concerns credentials, though the surrounding context matters. | Legitimate login instructions can match. Negation handling is limited, and indirect or non-English requests can be missed. |
| Link destination mismatch | 10 | A displayed URL or domain leads to a different host. Common tracking links limit the strength of this signal. | Tracking and alternate service hosts can match. Descriptive text, shortened links and later redirects can hide the destination. |
| IP-based URL | 10 | An IPv4 or IPv6 literal in the URL host removes the usual domain cue. There are common operational uses. | Lab and administration links can match. Ordinary DNS names can point to harmful content. |
| Unusual domain extension | 5 | A configured final DNS label is weak context. Any domain extension can host legitimate services. | The list can become stale. Common extensions can also be abused. |

The bands are Low (0–15), Medium (16–39), High (40–69) and Critical
(70–100). The score is a heuristic for review. It cannot establish safety
or give a phishing probability.

### Domain and content choices

- The example reference domains are `acme.example`, `example.com`,
  `example.org` and `example.net`. Exact matches and subdomains separated
  by a dot are accepted before similarity checks. For example,
  `news.acme.example` is in scope for that domain and
  `acme.example.training.test` is outside it. This rule cannot authenticate
  the From header or verify sender ownership.
- The example unusual TLDs are `xyz`, `top`, `zip`, `click` and `invalid`.
  The reserved `invalid` suffix enables an offline test case. Both lists can
  be replaced through `Config` as shown in the [README](../README.md).
- Host checks handle HTTP(S), www-prefixed text and protocol-relative HTML
  destinations. The mismatch check ignores an initial `www.`, compares
  hosts only and skips ordinary prose and common file labels. Relative paths,
  unsupported schemes, images and dynamically generated links may be missed.
- English phrase patterns cover the subject and readable body. A password
  mention alone is insufficient. The wording rules suppress some nearby
  negations. They do not fully interpret intent, quotations or context.

## Browser interface

Flask renders one HTML template and serves local CSS, SVG and vanilla JavaScript.
This keeps the browser client small and avoids a build tool or external CDN.
The client manages input, loading, error and report states explicitly. It
requires a modern browser with JavaScript enabled.

- The browser sends only the active input to `POST /api/scan`. File selection
  and drag-and-drop use the same validation. Pasted text is counted in Unicode
  code points and measured separately in UTF-8 bytes. The server supplies the
  byte limit in the template and enforces it again on every scan.
- The client disables editing and repeated submissions during a request. It
  stops waiting after 30 seconds. Aborting a browser request cannot guarantee
  that server processing has stopped. Editing the input hides stale findings.
- The gauge, risk label and finding points come from the API. The browser
  has no scoring table. It shows every finding even at Low risk, plus check
  coverage, reasons for missing checks, any parsing warnings and the engine's
  measured duration. For example, `low_risk.txt` retains its filename and
  now scores 20 Medium.
- Side-by-side panels stack at narrow widths. A numeric score, written risk
  level, keyboard controls, focus indicators and live status messages support
  users who cannot rely on color or pointer input.
- The client uses text nodes for filenames, messages and returned strings.
  It never renders an email preview or turns message URLs into links. A
  same-origin content security policy restricts scripts, assets and requests.
  The browser sends email data to the Flask server for analysis only when
  the user submits the form. The client writes no messages to browser storage.
- Drafts remain in the open page while switching modes. Clear removes both
  drafts and leaves saved history intact. The application cannot control browser extensions or device-level
  retention. Restrict access to a trusted demo environment.

## Production runtime

### Packaging and permissions

A Docker image packages the application, interpreter, libraries and startup
instructions. A container runs a separate instance of that image. Replacing
a container discards its writable layer, so production history belongs in
shared PostgreSQL.

The Python 3.13 slim Bookworm base and binary wheels avoid shipping a compiler.
The dependency layer uses pinned runtime packages and leaves pytest out.
This requires wheels for the target platform. The base tag can receive patch
updates, so rebuild and retest before release.

The build context excludes everything by default. Add new runtime files to
`.dockerignore` and check the corresponding `COPY` instructions when changing
the app. This keeps development databases, secrets and unrelated files out of
the build. Root installs dependencies at build time. At runtime UID and GID
10001 can read the root-owned source without permission to overwrite it.
Gunicorn's optional control socket is disabled so the process needs no
writable home directory or additional management interface.
This limits the damage a compromised process could cause inside the container.

### Server and database lifecycle

Windows development uses `run.py` and Flask's loopback development server.
On Linux, Gunicorn is a WSGI server that manages worker processes and replaces
failed workers. The exec-form command lets the Gunicorn master receive stop
signals directly. It listens on all container interfaces at `PORT` (8000 by
default). Restrict which hosts can reach the published port.

Each synchronous worker handles one request at a time. Two workers allow
another request to proceed during a scan. This is a starting point for
measurement. Raising `GUNICORN_WORKERS` costs memory and can increase database
connections across replicas. With preloading disabled, each worker calls
`app:create_app()` after forking and creates its own SQLAlchemy pool.

The image sets `APP_ENV=production`. Supply `DATABASE_URL` only at runtime.
Production requires a PostgreSQL URL with a host and database name, and
unknown environment names fail startup. This prevents accidental local
history on each replica. Run `python -m flask --app app init-db` once with
schema creation privileges before opening the demo to clients. Keeping schema
creation separate avoids concurrent table creation and allows workers to
use more restrictive database permissions.

### Health and diagnostics

The Python standard library probe calls `GET /health` on loopback at the
configured port, with a three-second socket timeout. Docker expects HTTP 200
every 30 seconds, allows ten seconds for startup and limits each probe to
five seconds. Three consecutive failures after startup mark the container
unhealthy. The status alone does not restart it. A healthy process can still
have an unavailable database. Monitor database-backed requests separately.

Gunicorn sends access summaries to stdout and errors to stderr. Access
records omit URLs, headers, user identities and bodies. The error filter
suppresses exception details and rejected request data. This reduces
diagnostic detail, so reproduce failures with synthetic inputs in a
controlled environment. Avoid logging secrets even when troubleshooting.

Local tests cover configuration, log filtering and a simulated probe.
The [Docker checks](../README.md#docker-verification-on-a-future-linux-container-host)
still need a Linux container runtime and a disposable PostgreSQL database
to verify the build, worker startup, health status, logs and persistence.

## Terraform foundation

### Independent roots and state

Infrastructure as Code expresses the desired environment in text that can
be reviewed alongside the app. A Terraform resource describes an object
to manage, such as a subnet. The HashiCorp AWS provider supplies resource
schemas and implements the API calls used during deployment. The registry
accepts Terraform 1.10+ and infrastructure requires 1.11+ for write-only
arguments. Both require Terraform 1.x and AWS provider 6.x.
Each provider lock file records the exact selection and package checksums.
Preserve both files and review any provider upgrades.

State maps resource addresses to real objects. The local backends use
`registry.tfstate` and `infrastructure.tfstate` in their respective roots.
This lets the network change independently of the image repository. The
roots share no state or automatic dependency, so the operator coordinates
the order. Local state avoids extra services for a single-operator demo.
It requires secure backups and does not coordinate separate working
copies. Protect state, backups, saved plans and private variable files.
Losing state can leave billable resources unmanaged.

### Private image registry

Amazon Elastic Container Registry (ECR) supports Docker image pushes and
pulls, AWS identity-based access and image lifecycle policies. S3 stores
objects and would require a separate registry or a custom image archive
workflow. Docker Hub supports image distribution but would introduce a
separate account and private pull credentials for this demo.

The dedicated `phishguard-demo` repository uses ECR's default AES-256
encryption at rest. Immutable tags require a unique tag per build. One
lifecycle rule expires images beyond the three newest by push time,
including untagged images. Expiration is asynchronous. This limits retained
image count over time, without a hard storage cap. Check that active and
rollback images remain available before publishing more builds.

Create the registry first, use `repository_url` to publish a verified
image, then bring up the application environment. During final cleanup,
preserve any required data, remove dependent workloads and infrastructure,
verify removal, then delete the registry last. The demo explicitly enables
`force_delete`, so even a nonempty repository can be removed. This can
permanently erase releases needed by replacement instances. No image was
uploaded and no cloud resources were created in this step.

### Network placement and routes

The Virtual Private Cloud (VPC) provides a dedicated IPv4 network at
`10.42.0.0/16`. DNS resolution and DNS hostnames are enabled for service
names and database connectivity. Availability Zones (AZs) are
separate failure domains within a Region. The operator supplies two
distinct standard zone names, since access varies by account. Terraform
checks their format and Region prefix locally. It cannot establish actual
availability during validation.

| Position in `availability_zones` | Public subnet | Private database subnet |
| --- | --- | --- |
| First | `10.42.0.0/24` | `10.42.16.0/24` |
| Second | `10.42.1.0/24` | `10.42.17.0/24` |

Keep the zone list in a stable order. Changing its order changes the
subnet address assignments and can require replacement. Two database
subnets provide placement options. The Single-AZ database has one active instance.

Route tables determine the next hop for a destination. All four subnets
have explicit table associations. Both tables include the automatic
VPC-local route for communication between tiers. The public table adds
`0.0.0.0/0` through an Internet Gateway, which connects public IPv4
addresses to the internet. The public subnets enable automatic public IPv4
assignment for application hosts. The private database table has no default
route and database subnets disable public IPv4 assignment.

The intended application hosts can reach public HTTPS services through
the gateway using their public addresses. A NAT Gateway would add hourly
and traffic charges. Excluding it saves that cost while retaining public
IPv4 charges and requiring strict host ingress controls. Database subnets
need no internet access. No additional VPCs or endpoints are defined.

### Security group rules

Security groups are stateful allowlists attached to network interfaces.
Replies to an allowed connection need no reverse rule. For a new connection
between tiers, both source egress and destination ingress must permit it.
References to another group follow changes in instance addresses.

| Group and direction | Peer | TCP port | Reason |
| --- | --- | ---: | --- |
| ALB inbound | Explicit trusted IPv4 CIDRs | 80 | Restrict demo HTTP to the chosen clients. |
| ALB outbound | EC2 group | 8000 | Forward requests and health probes to Gunicorn. |
| EC2 inbound | ALB group | 8000 | Prevent direct public access to the application listener. |
| EC2 outbound | Any IPv4 destination | 443 | Reach the registry, image layers and AWS APIs over HTTPS without private endpoints. |
| EC2 outbound | RDS group | 5432 | Open PostgreSQL sessions for scan history. |
| RDS inbound | EC2 group | 5432 | Limit database clients to the application tier. |

The RDS group has no outbound initiation rule. No group allows inbound
SSH. The HTTPS egress rule also permits other IPv4 destinations on that
port. It does not filter domain names. The scanner continues to analyze
messages locally without following links. Keep the Gunicorn port
and load balancer target settings aligned with both port 8000 rules.

**Plain HTTP is for a restricted, synthetic-email demonstration only.**
Trusted CIDRs limit client locations. Traffic remains unencrypted and
history remains shared. Require TLS and appropriate access controls
before any broader use.

See the [validation instructions](../README.md#check-the-configuration-without-deploying).
Formatting and provider schema checks cannot verify live service behavior,
account limits, routing or actual deployment costs.

## Application infrastructure

The internet-facing ALB forwards trusted HTTP 80 requests to Gunicorn on
8000. The Auto Scaling group spans both public subnets with minimum,
desired and maximum capacity fixed at two. ELB health checks allow ten
minutes for bootstrap. Rolling template refreshes can reduce capacity to
one healthy host while replacing the other. No demand scaling is configured.
ALB checks `/health` for HTTP 200. Monitor database availability separately.
The CloudWatch dashboard and alarms use built-in service metrics.

The launch template resolves the public Amazon Linux 2023 x86_64 AMI
parameter. A newer AMI can trigger replacement on a later deployment.
Hosts require IMDSv2, use encrypted disposable gp3 disks, have no SSH key
and use standard CPU credits on T2, T3 and T3a to avoid surplus charges.
CPU throttling is possible. The ALB, two hosts, public IPv4 addresses,
storage and RDS incur costs even when idle.

### Bootstrap and permissions

The instance profile permits ECR login, pulls from the one demo repository,
agent communications and `ssm:GetParameter` on the exact database parameter.
Login and agent channel operations need wildcard resources. A custom policy
avoids broad parameter reads. Restrict operator Run Command access because
it grants privileged host execution.

Bootstrap starts the SSM agent, installs Docker, downloads the public RDS
trust bundle and pulls the specified digest. It uses temporary Docker
login storage, retries transient failures and reports the failing stage.
A rerun replaces only the named application container after prerequisites
succeed. Docker restarts it after failures and reboots unless explicitly
stopped. A failing health check alone does not restart a container.

### PostgreSQL and credentials

Private Single-AZ PostgreSQL 16 uses 20 GiB encrypted gp3 storage, one day
of backups and no standby. An outage affects both hosts. RDS enforces TLS
and the client uses `verify-full` with a read-only CA bundle. Check the
parameter group is active and TLS is negotiated before the demo. Cleanup
removes automated backups and skips the final snapshot.

Terraform passes an ephemeral sensitive password to the write-only RDS
password and SSM SecureString fields. This keeps the supplied values out
of plans and state. Protect both artifacts and backups with restricted
access and encrypted storage because they still contain deployment metadata
and may include other sensitive fields. Keep the original password in a
separate secure store. Parameter Store uses its default encryption key.

Both hosts fetch the URL at launch and pass it by environment variable
name. Docker administrators can read the container environment. The demo
reuses the privileged database owner. Run the [one-time schema command](../README.md#future-deployment-and-cleanup-order)
on one host. A production deployment should separate schema privileges
from a limited application role.

Write-only values cannot be compared for drift. Increment
`db_credential_version` when changing the password or connection settings.
This updates the parameter and triggers host replacement. Schedule a
maintenance window because existing containers retain the old URL and
database changes apply immediately. Verify both replacements before reuse.

### Monitoring

EC2 widgets use `AWS/EC2` and `AutoScalingGroupName` so replacement hosts
contribute to the same series. Basic monitoring reports CPU every five
minutes and status checks every minute. The CPU alarm tracks sustained
group average load. The maximum series can reveal one busy host while
the group average is below the threshold.

ALB metrics use `AWS/ApplicationELB` and the ALB ARN suffix. Target metrics
also use the target group ARN suffix. The healthy-target alarm uses the
minimum across observations to catch low counts even when some ALB nodes
report higher counts. An alarm is possible during startup or replacement.
The server-error alarm adds the two one-minute 5XX counts and treats an
empty error period as non-breaching. RDS metrics use `AWS/RDS` and
`DBInstanceIdentifier`. See the [monitoring runbook](../README.md#cloudwatch-monitoring)
for thresholds and triage.

Terraform provisions the three-day log group before the instance role policy
and launch template. The Docker `awslogs` driver uses the instance profile
and one IMDSv2-derived stream name per host. The role can create streams and
write events only in that group under the instance ID prefix. Cloud-init
diagnostics stay on the host. The app uses its existing sanitized logs.
Non-blocking delivery keeps Gunicorn responsive during a delivery outage
and can drop events when the one MiB buffer fills. Check the Docker daemon
journal if the app runs but events are absent.

The dashboard uses standard metrics without an agent, detailed EC2 monitoring
or custom metrics. CloudWatch Logs ingestion and retention, dashboards and
alarms can incur charges. The three alarms have no notification actions.
