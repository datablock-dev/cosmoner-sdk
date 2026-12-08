# cosmoner-sdk

Official Python SDK for [Cosmoner](https://cosmoner.com), the cloud platform
for apps, databases, storage, domains and email. Full documentation is at
<https://cosmoner.com/docs/sdk>.

## Installation

```bash
pip install cosmoner-sdk
```

## Usage

```python
from cosmoner import Cosmoner

client = Cosmoner(
    api_key="your-api-key",
    project_id="your-project-id",
)

# Send to a single recipient
result = client.email.send(
    credential_id="your-credential-id",
    to="recipient@example.com",
    subject="Hello from Cosmoner",
    html="<h1>Hello!</h1><p>This is a test email.</p>",
)
print(result["data"]["messageId"])

# Send to multiple recipients (up to 50)
client.email.send(
    credential_id="your-credential-id",
    to=["alice@example.com", "bob@example.com"],
    subject="Team Update",
    text="Plain text email body",
    reply_to="noreply@yourdomain.com",
)
```

## Configuration

| Parameter     | Required | Default                    | Description                                        |
| ------------- | -------- | -------------------------- | -------------------------------------------------- |
| `api_key`     | Yes      | —                          | Your Cosmoner API key                              |
| `project_id`  | No       | —                          | Default project; can also be passed per call       |
| `base_url`    | No       | `https://api.cosmoner.com` | API base URL override                              |
| `timeout`     | No       | `30.0`                     | Per-request timeout in seconds                     |
| `max_retries` | No       | `2`                        | Retries for transient failures (see [Retries](#retries)) |

`project_id` is optional so one client can span projects. Pass it per call to
override the default:

```python
client = Cosmoner(api_key="your-api-key")

client.email.send(project_id="proj-2", credential_id="...", to="...", subject="...", text="...")
```

## Async

`AsyncCosmoner` mirrors the sync client method for method:

```python
from cosmoner import AsyncCosmoner

async with AsyncCosmoner(api_key="your-api-key", project_id="your-project-id") as client:
    await client.email.send(
        credential_id="your-credential-id",
        to="recipient@example.com",
        subject="Hello",
        text="Hi there",
    )
```

Both clients hold a connection pool. Use them as context managers, or call
`client.close()` / `await client.aclose()` when you are done.

## Retries

Transient failures are retried automatically with exponential backoff and full
jitter, honouring `Retry-After` when the API sends it.

- **429** is always retried — the request was rejected before it was processed,
  so replaying it cannot duplicate a side effect.
- **Timeouts and 5xx** are retried only for idempotent methods. A write such as
  `email.send` is *not* replayed, because the API may have completed the send
  before failing to answer. `sms.send` is the exception: the API collapses a
  repeated idempotency key, so it is retried (see [SMS](#sms)).

Set `max_retries=0` to disable retries entirely.

## Email

### `client.email.send(...)`

Takes either raw content — a `subject` with `html`, `text` or both — or a
stored template named by `template_id`, which supplies all three. Mixing the
two raises `ValueError` before anything is sent.

| Parameter            | Type                     | Required | Description                          |
| -------------------- | ------------------------ | -------- | ------------------------------------ |
| `credential_id`      | `str`                    | Yes      | SMTP credential ID                   |
| `to`                 | `str \| list[str]`       | Yes      | Recipient(s), max 50                 |
| `subject`            | `str`                    | Yes*     | Email subject line                   |
| `html`               | `str`                    | No*      | HTML body                            |
| `text`               | `str`                    | No*      | Plain text body                      |
| `template_id`        | `str`                    | No*      | A stored template's id or alias      |
| `template_version`   | `int`                    | No       | Positive integer; defaults to the published version |
| `template_variables` | `Mapping[str, Any]`      | No       | Values for the variables the template declares |
| `reply_to`           | `str \| list[str]`       | No       | Reply-to address(es), max 5          |
| `project_id`         | `str`                    | No       | Overrides the client-level project   |

\* Pass `subject` with at least one of `html` or `text`, or pass `template_id`
and none of the three. `credential_id`, `to` and `subject` may be passed
positionally; everything else is keyword-only.

```python
result = client.email.send(
    credential_id="your-credential-id",
    to="recipient@example.com",
    template_id="welcome",
    template_variables={"name": "Ada"},
)
print(result["data"]["messageId"], result["data"]["template"]["version"])
```

A template send's response names what was rendered under `data["template"]`
(`id`, `alias`, `version`). It needs an API key with `email-templates:read` as
well as `email:write`. The API answers 404 for an unknown template or version,
409 (`EMAIL_TEMPLATE_NOT_PUBLISHED`) when no version has been published, 422
when the variables do not match what the template declares or rendering hits a
limit, and 503 when the template is briefly unavailable.

### Sending domains

| Method | Description |
| --- | --- |
| `list_domains(*, project_id=None)` | Every sending domain with its SMTP credentials and DNS records |
| `create_domain(*, domain_id, project_id=None)` | Sets up email on a domain already in the project (`client.domains`); returns the sending domain with its `dnsRecords` |
| `create_external_domain(*, domain_name, project_id=None)` | Sets up email on a domain whose DNS is managed elsewhere, adding it to the project as `PENDING` |
| `verify_domain(email_domain_id, *, project_id=None)` | Checks the DNS records and returns each one's `verified` and `error`; the domain goes `ACTIVE` once all resolve |
| `limits(*, project_id=None)` | The email `plan`, quotas and limits, what was sent this month, day and hour, and any pause or pending limit request |
| `get_domain(email_domain_id, *, project_id=None)` | One sending domain; adds `sending` (`identity`, `billingRequired`) |
| `delete_domain(email_domain_id, *, project_id=None)` | Permanently removes a sending domain; the API answers 204, so it returns `None` |
| `create_credential(email_domain_id, *, label, from_address, project_id=None)` | Issues an SMTP credential; `from_address` must be on the domain. Returns `smtpPassword` once |
| `delete_credential(email_domain_id, credential_id, *, project_id=None)` | Revokes an SMTP credential, so anything sending with it stops working; returns `None` |

`create_domain` answers 409 when email is already set up on the domain, and
`create_external_domain` when the project already has the domain — use
`create_domain` for it. The first `verify_domain` that activates a domain puts
the project's email plan on its subscription, so a project that cannot be billed
is refused with 402.

## SMS

Text messages sent from a project's prepaid balance, under a sender name the
project has had approved. `from` is a Python keyword, so the sender is `from_`.

```python
sent = client.sms.send(
    from_="Acme",
    to="+46701234567",
    message="Your order has shipped.",
    idempotency_key=f"order-{order_id}-shipped",
)
print(sent["data"]["message"]["status"], sent["data"]["balance"])
```

| Method | Description |
| --- | --- |
| `account()` | Balance, auto top-up, daily part limit and usage, and the price of a part per destination |
| `send(*, from_, to, message, idempotency_key=None)` | Sends one SMS; `to` is E.164. Longer texts go as up to six parts, each charged |
| `list_messages(*, limit=None, cursor=None)`, `get_message(message_id)` | The message log, newest first, with each message's delivery `status` |
| `list_senders()` | The project's sender names, at every stage of review |
| `create_sender(*, name, purpose)` | Asks for a sender name; only an `APPROVED` one can send |
| `request_sender_review(sender_id, *, message)` | Asks a person to review a name that was rejected automatically |
| `delete_sender(sender_id)` | Removes a pending or approved name and returns `None`; a rejected one stays (409) |
| `list_top_ups(*, limit=None, cursor=None)` | Top-ups, newest first |
| `preview_top_up(*, amount)` | What buying `amount` would charge: tax, account credit, and the card charge |
| `create_top_up(*, amount)` | Buys credit now; `PAID`, or `PENDING` with a `paymentUrl` when the card asks for confirmation |
| `set_auto_top_up(*, enabled, threshold=None, amount=None)` | Buys `amount` whenever a send leaves the balance below `threshold` |

Every method also takes `project_id=`. The lists page with the previous page's
`nextCursor` as `cursor`.

Reads need `sms:read`, and sending and managing senders `sms:write`. Buying
credit charges the project's card, so `create_top_up` and `set_auto_top_up` need
`billing:write` and `preview_top_up` needs `billing:read`. Amounts are whole minor units
(öre or cents) of the project's billing currency, before VAT. Every SMS route
answers 404 while SMS is not enabled for the project.

Sending is paid for from the prepaid balance before the message goes out: 402
when the balance cannot cover it, 403 when the sender is not approved or SMS is
suspended, 422 when the number is not a mobile number in a country on sale, and
429 once the project's daily part limit is reached.

`send` is the one write the client retries after a timeout or 5xx. Each send
carries an `Idempotency-Key`, reused across retries, and the API answers a
repeat with the message it already sent instead of sending and charging again.
Pass your own key (`idempotency_key`) to make a send safe to repeat across calls or
processes; reusing one for a different message is a 409
(`SMS_IDEMPOTENCY_MISMATCH`). `create_top_up` is not retried, since the charge
may have gone through: check `list_top_ups` before trying again.

## Apps

Rolls an image app onto a new image and waits for the result. Only image apps
pulling from a Cosmoner registry can be deployed this way.

```python
started = client.apps.deploy("app-id", tag="1.4.0")

deployment = client.apps.wait_for_deployment(
    "app-id",
    started["data"]["id"],
    on_poll=lambda d: print(d["phase"]),
)
if deployment["phase"] != "ACTIVE":
    raise SystemExit(deployment["error"])
```

| Method | Description |
| --- | --- |
| `list(*, project_id=None)` | Every app in the project, newest first |
| `get(app_id, *, project_id=None)` | One app by id |
| `update(app_id, *, name=…, build_command=…, run_command=…, output_dir=…, public_port=…, internal_port=…, auto_deploy=…, image_deploy_policy=…, instances=…, project_id=None)` | Changes the settings given and returns the app |
| `delete(app_id, *, project_id=None)` | Permanently deletes an app |
| `logs(app_id, *, type, project_id=None)` | Recent log lines; `type` is `"BUILD"` or `"RUN"`, anything else raises `ValueError` |
| `deploy(app_id, *, tag=None, digest=None, project_id=None)` | Starts a deployment and returns it without waiting |
| `get_deployment(app_id, deployment_id, *, project_id=None)` | One deployment's current phase |
| `wait_for_deployment(app_id, deployment_id, *, interval=3.0, timeout=600.0, on_poll=None, project_id=None)` | Polls until the deployment finishes |
| `list_deployments(app_id, *, project_id=None)` | The twenty most recent deployments, newest first, each with `current` and `rollbackable` |
| `rollback(app_id, deployment_id, *, project_id=None)` | Puts the app back on that deployment's image without building; returns the new deployment without waiting |
| `preview(*, size, project_id=None)` | Prices an app of `size` without creating it |
| `create_draft(*, size, region, name=None, app_type=None, git_provider=None, …, project_id=None)` | Saves the settings as a free draft and returns its `draftId` |
| `create(*, draft_id, size, project_id=None)` | Creates the app from a draft and charges for it; returns `appId` |
| `sizes(app_id, *, project_id=None)` | `currentSize`, whether it is `resizable`, and the `sizes` it can move to |
| `resize_preview(app_id, *, size, project_id=None)` | Prices a resize; adds `direction`, `creditBack` and `currentMonthly` |
| `resize(app_id, *, size, project_id=None)` | Moves the app to `size`, charging the difference immediately |

A draft costs nothing and expires after 24 hours. `create_draft` takes the
app's settings as snake_case arguments — `git_repo`, `git_branch`,
`source_dir`, `build_strategy`, `build_command`, `run_command`, `output_dir`,
`public_port`, `internal_port`, `auto_deploy`, `container_registry`,
`container_image`, `container_public_port`, `image_deploy_policy`, `instances`
— and sends only those given, under their camelCase API names.

`update` sends only the arguments you pass, under their camelCase API names, and
raises `ValueError` when you pass none. `image_deploy_policy` is `"TAG"`,
`"NEWEST"` or `"MANUAL"`. Pass `None` to `build_command`, `run_command`,
`output_dir`, `public_port` or `internal_port` to clear it.

Pass `tag` or `digest` (`sha256:` plus 64 hex characters) to deploy that image
from the repository the app already pulls from, or neither to re-resolve the
image the app names now. Passing both raises `ValueError`.

`wait_for_deployment` returns the deployment in whichever phase it finished —
`ACTIVE`, `ERROR`, `CANCELED` or `SUPERSEDED` — so check `phase` yourself. It
raises only when a request fails, or `TimeoutError` once `timeout` seconds pass,
in which case the deployment keeps going server-side. `interval` and `timeout`
are in seconds.

`rollback` works for apps built from a repository as well as image apps, and
only the image goes back: the app keeps its current environment variables and
settings. Pick a deployment `list_deployments` marks `rollbackable`, then pass
the new deployment's `id` to `wait_for_deployment`.

## Hosting

Reads a project's shared hosting sites and where to reach their files. Needs an
API key with `hosting:read`.

| Method | Description |
| --- | --- |
| `list(*, project_id=None)` | Every site in the project that has not been deprovisioned |
| `get(site_id, *, credentials=False, project_id=None)` | One site; `credentials=True` adds `sftpPassword` |
| `access(site_id, *, project_id=None)` | `username`, `host`, `sftp.port` and `ssh.port`/`ssh.enabled` |
| `delete(site_id, *, project_id=None)` | Permanently deletes a site |
| `prices(*, project_id=None)` | Each tier's `monthly` and `yearly` price in minor units, with its `currency` |
| `preview(*, tier, extra_storage_gb=0, billing_interval=None, project_id=None)` | Prices a site without creating it; `billing_interval="YEAR"` quotes a year paid upfront |
| `create(*, site_name, tier=None, billing_interval=None, php_version=None, database=None, extra_storage_gb=None, project_id=None)` | Creates a site and charges for it; `database` names a database to create with it, and `billing_interval="YEAR"` pays a year upfront |
| `set_renewal(site_id, *, renew, project_id=None)` | Turns a year-paid site's renewal off (the site is deleted when its year ends) or back on |
| `image(site_id, *, project_id=None)` | The build the site runs, the `update` it can take, any `forcedUpdate` deadline, the `rollback` it can return to, and `php` with the `offered` versions |
| `update_image(site_id, *, project_id=None)` | Moves the site to the newest patched build of its PHP version |
| `rollback_image(site_id, *, project_id=None)` | Returns the site to the build before its last change, within 7 days |
| `set_php_version(site_id, *, php_version, project_id=None)` | Moves the site to another offered PHP version |
| `mail(site_id, *, project_id=None)` | Whether the site's PHP `mail()` sends, as whom, and the verified `domains` it could send from |
| `enable_mail(site_id, *, email_domain_id, local_part, project_id=None)` | Lets the site send as `<local_part>@<domain>`; every email is billed |
| `disable_mail(site_id, *, project_id=None)` | Stops the site sending and deletes its SMTP credential |
| `domains(site_id, *, project_id=None)` | The hostnames attached to the site and what each does |
| `attach_domain(site_id, *, hostname, kind=None, path=None, redirect_target=None, redirect_status=None, project_id=None)` | Attaches one of the project's verified domains, or a subdomain of one; `data.dnsRecordsCreated` says whether the DNS records were added for you |
| `update_domain(site_id, domain_id, *, kind=None, path=None, redirect_target=None, redirect_status=None, project_id=None)` | Replaces what an attached hostname does; with no `kind` it serves its default folder |
| `detach_domain(site_id, domain_id, *, project_id=None)` | Detaches a hostname; a folder it served stays |

The password needs no scope beyond `hosting:read`, so guard the key accordingly.

A site paid by the year is charged a year of its tier upfront, for less than
twelve monthly payments; extra storage and backups stay monthly. The
year is not refunded. `set_renewal` answers 400 for a site paid monthly.

`update_image`, `rollback_image` and `set_php_version` restart the site before
they return, and each returns the image status afterwards. Only the versions in
`php.offered` are accepted; the API owns that list, so the SDK does not check
it. A site never changes build on its own, except for a fix to a critical or
known-exploited vulnerability, applied during the night after
`forcedUpdate.deadline`. These need `hosting:write`; `enable_mail` and
`disable_mail` need `email:write` as well. The domain methods need
`hosting:write`, apart from `domains`, which needs `hosting:read`.

## Other namespaces

Each of these manages one kind of resource and returns the API envelope, or
`None` where the API answers 204. Every method takes `project_id=` to override
the client default, except `projects` and `catalog`, which work across the
account and never use the default project. A method taking an id raises `ValueError` on an empty
one before sending anything. Every `delete` is permanent.

| Namespace | Methods |
| --- | --- |
| `projects` | `list()`, `get(project)`, `update(project, *, name)`, `delete(project)` — by id or slug; see below |
| `catalog` | `server_sizes()`, `server_regions()`, `server_images()`, `redis_plans()`, `redis_regions()`, `databases()`, `app_sizes()`, `app_regions()` — what can be created; account-wide, so never uses the default project |
| `servers` | `list()`, `get(server_id)` — adds the installed `sshKeys`; `preview(*, size, provider=None)`, `create(*, name, size, region, image=None, ssh_key_ids=None, provider=None)`, `update(server_id, *, name)`, `power_on(server_id)`, `power_off(server_id)`, `reboot(server_id)` — see below; `delete(server_id)` |
| `ssh_keys` | `list()`, `create(*, name, public_key)`, `generate(*, name)` — returns `privateKey` once; `delete(ssh_key_id)` — see below |
| `databases` | `list()` (every kind), `list_dedicated()`, `get_dedicated(database_id)`, `preview_dedicated(*, size)`, `create_dedicated(*, name, size, version, region, engine=None)`, `delete_dedicated(database_id)`, `list_shared()`, `get_shared(tenant_id)`, `rotate_shared_password(tenant_id)` — returns the new password once; `delete_shared(tenant_id)` |
| `redis` | `list()`, `get(redis_id)`, `preview(*, plan)`, `create(*, name, plan, region, persistence=None)`, `delete(redis_id)` |
| `domains` | `list()`, `get(domain)`, `create(name)`, `verify(domain)`, `delete(domain)` — by id or name, such as `example.com` |
| `buckets` | `list()` — there is no single-bucket read; `preview(*, tier=None)`, `create(*, name, region, tier=None, public_access=None, versioning=None, cdn_enabled=None)`, `delete(bucket_id)` also deletes every object in it and its access credentials |
| `registries` | `list()`, `get(registry_id)`, `preview()`, `providers()`, `create(*, name, region, provider=None)`, `delete(registry_id)` — also deletes every repository and image in it |
| `iam` | `list()`, `get(iam_user_name)` — the list holds `credentials` plus partial-failure `errors`; `create(*, label, storage_access=None, bucket_ids=None, registry_access=None, repository_ids=None)` — returns `secretAccessKey` once; `delete(iam_user_name)` returns `None` |
| `members` | `list()` — members and pending invitations |
| `invoices` | `list(*, status=None, created_gte=None, created_lte=None, limit=None, starting_after=None)` — one page, newest first; `export(*, status=None, created_gte=None, created_lte=None)` — every match, up to 1,000; `get(invoice_id)` — each with `invoicePdfUrl`. Needs `billing:read` |

Two of these return a credential, and each needs only the namespace's read
scope, so guard keys that carry it: `databases.get_dedicated` always includes
`connectionUri`, a full connection URI with the password, and `redis.get`
always includes the plaintext `password`.

### Credentials returned once

`iam.create`, `email.create_credential`, `ssh_keys.generate` and
`databases.rotate_shared_password` each return a credential exactly once —
`secretAccessKey`, `smtpPassword`, `privateKey` and `password` (also inside
`connectionUri`). Rotating stops the old password working at once.
The API keeps only a hash or nothing at all, so no later read returns it: store
it from that response.

```python
key = client.iam.create(label="CI", storage_access="read", bucket_ids=["bkt-1"])
key["data"]["secretAccessKey"]  # store it now; it cannot be read again
```

`iam.create` needs at least one of `storage_access` (`"read"` or `"write"`) and
`registry_access` (`"pull"` or `"push"`), and `label` is 1–20 characters.
Omitting `bucket_ids` or `repository_ids`, or passing an empty list, grants
every bucket or repository, including ones created later. Passing ids without
their access raises `ValueError`. `ssh_keys.generate` returns an RSA 4096 key in
PKCS#1 PEM (`-----BEGIN RSA PRIVATE KEY-----`) and registers its public half.

`domains.create` adds a domain you already own; buying one is not available
through the SDK. Its response carries `verificationRecord`, the TXT record to
publish before calling `domains.verify`. `domains.delete` answers 409 while an
app or email domain still uses the domain.

### Paid creates

Every `create` above, and `apps.resize`, **charges the project's saved card
immediately** with a prorated invoice. A project that cannot be billed is
refused with a 402 (`ORG_PAYMENT_METHOD_REQUIRED`,
`BILLER_PAYMENT_METHOD_REQUIRED` or `PAYMENT_REQUIRED`) before anything is
created. Price it first with the matching `preview`:

```python
sizes = client.catalog.server_sizes()["data"]
price = client.servers.preview(size="s-1vcpu-1gb")["data"]
print(price["monthly"], price["currency"])  # 600 USD — minor units, before tax

client.servers.create(name="web", size="s-1vcpu-1gb", region="fra1")
```

A preview returns `subtotal`, `tax`, `creditApplied`, `dueToday`, `monthly`,
`currency` and `nextBillingDate`, every amount an integer in minor units.
`monthly` is exact and excludes tax; `dueToday` is an estimate for a project
that already has a subscription, because the real charge is prorated onto it.
The bucket preview prices the tier fee only, since CDN traffic is metered, and
the registry preview the base fee only, since storage and egress are metered.

Server, Redis, dedicated database and bucket creates return `{"deployed": True}`
with no id — list the namespace and match by name. Servers start
`PROVISIONING`, Redis and databases `CREATING`. A registry create returns its
`id`, and an app create its `appId`.

### Servers and projects

`servers.update` renames a server; the name is lowercase letters, digits and
hyphens, 1–63 characters. `power_on`, `power_off` and `reboot` are
asynchronous: each returns the server `PROVISIONING` while the action runs, so
read it with `servers.get` to see where it settles. `power_off` is a hard power
cut, like pulling the plug. Each answers 409 while the server is still being
provisioned, or when it is already running (`power_on`) or not running
(`power_off`, `reboot`).

`projects.update` renames a project (1–100 characters) and needs an owner or
admin; it answers 409 when you already have a project of that name.
`projects.delete` needs the owner and is irreversible. It is refused with 409
while the project still holds resources — servers, apps, databases and so on —
so delete those first.

`ssh_keys.delete` removes the key from the project, not from servers it was
already installed on: `stillAuthorisedOn` in the response counts them.

## Secrets

Stores the values a deployment file refers to with `from_secret`. Needs an API
key with `secrets:read`, and `secrets:write` to change anything.

```python
secret = client.secrets.create("DB_PASSWORD", "hunter2", environment="production")
secret["data"]["value"]        # "hunter2" — returned here and nowhere else
secret["data"]["maskedValue"]  # "hu••••r2", safe to display

listed = client.secrets.list(environment="production")
# name, environment, version, who changed it and when — never the value
```

| Method | Description |
| --- | --- |
| `list(*, environment=None, project_id=None)` | Metadata for every secret, or for one environment |
| `get(secret_id, *, project_id=None)` | One secret's metadata, without its value |
| `create(name, value, *, description=None, environment=None, project_id=None)` | Stores a secret; returns the plaintext once |
| `update(secret_id, value, *, description=None, project_id=None)` | Replaces the value and bumps `version` |
| `delete(secret_id, *, project_id=None)` | Removes it |
| `usage(*, project_id=None)` | How many secrets the project holds and may hold |
| `audit(secret_id, *, project_id=None)` | Who changed it and when, never to what |

A secret's value is encrypted at rest and returned exactly once, by the call
that sets it. No route decrypts one, so a lost value is replaced rather than
recovered.

Two API behaviours are worth knowing before you debug them:

- **Writes need an owner or admin role.** The API checks the role the key acts
  with independently of its scopes: a project key acts with its service
  account's role, a personal access token with its holder's. A key on a
  `developer` service account is refused with a 403 even when it carries
  `secrets:write`.
- **Creating is rate-limited** to 100 per project every 10 minutes, shared by
  every key and machine working on the project, and a project at its secret
  limit answers 402.

## Variables

The plaintext sibling of secrets, for non-sensitive configuration a deployment
file refers to with `from_variable`. Needs `variables:read`, and
`variables:write` to change anything.

```python
client.variables.create("LOG_LEVEL", "debug")
client.variables.list()["data"][0]["value"]  # "debug" — returned on every read
```

| Method | Description |
| --- | --- |
| `list(*, environment=None, project_id=None)` | Every variable, values included |
| `get(variable_id, *, project_id=None)` | One variable, value included |
| `create(name, value, *, description=None, environment=None, project_id=None)` | Stores a variable |
| `update(variable_id, *, value=None, description=None, project_id=None)` | Changes the value, the description, or both |
| `delete(variable_id, *, project_id=None)` | Removes it |

That values are returned in full is the difference between the two resources,
not an oversight: anything worth hiding belongs in `client.secrets`.

`AsyncCosmoner` exposes the same two namespaces, with `await`.

## Deployment files

Validates a `.cosmoner/deployment.yaml` — the file you commit to describe how a
repository deploys — without an API key or a network call.

```python
from pathlib import Path

from cosmoner import validate_deployment

result = validate_deployment(Path(".cosmoner/deployment.yaml").read_text())

for issue in result.issues:
    print(f"{issue.severity} {issue.path}: {issue.message}")
```

```
error services.0.run_command: Static sites cannot define a run_command
warning services.0.prot: Unknown field "prot" — it will be ignored
```

Warnings are things the platform tolerates and you probably did not mean. An
unknown key is the main one: the platform drops it rather than rejecting the
file, so a template written for a newer field still applies its known settings
against an older deploy. Treating that as fatal here would reject files the
platform accepts, so it is reported as a warning that names the consequence.
Pass `strict` when you would rather not let a typo through — it changes the
verdict, not the finding.

`template` is the file as the platform reads it: defaults applied, unknown keys
dropped. Comparing it against what you wrote is the point — it is the settings
that will actually arrive.

The same check is available on the command line, for CI or a pre-commit hook,
without installing anything:

```bash
npx @cosmoner/cli validate --strict
```

### `validate_deployment(source, *, strict=False)`

| Parameter | Type | |
| --- | --- | --- |
| `source` | `str` | The file as written — raw text, not a parsed object. |
| `strict` | `bool` | Treat warnings as errors. Defaults to `False`. |

Returns a `DeploymentValidationResult` with `valid`, `issues`, `template`, and
`errors` / `warnings` for the two halves of `issues`.
`validate_deployment_document(document, *, strict=False)` is the same check over
an already-parsed object.

`DEPLOYMENT_FILE_PATHS` lists the locations the platform checks, in the order it
checks them, and `APP_SCHEMA_URL` is the published JSON Schema an editor can be
pointed at.

Note that these files are read as YAML 1.2, which is what the platform does:
`autodeploy: yes` is the string `"yes"`, not a boolean. PyYAML's own default
would disagree, so this SDK narrows its loader to match.

## Error Handling

Every failure raises a subclass of `CosmonerError`, so you can catch broadly or
narrowly:

```python
from cosmoner import Cosmoner, CosmonerError, RateLimitError

try:
    client.email.send(...)
except RateLimitError as e:
    print(e.retry_after)  # seconds, when the API supplies it
except CosmonerError as e:
    print(e.code)     # e.g. "INSUFFICIENT_SCOPE"
    print(e.status)   # e.g. 403
    print(e.details)  # field-level validation errors, when present
    print(e.docs_url) # page explaining the fix, when the API links one
    print(str(e))     # Human-readable message
```

| Exception                  | Raised on                                     |
| -------------------------- | --------------------------------------------- |
| `ValidationError`          | 400, 422                                      |
| `AuthenticationError`      | 401                                           |
| `InsufficientScopeError`   | 403 — API key is missing a `resource:action`  |
| `NotFoundError`            | 404                                           |
| `ConflictError`            | 409                                           |
| `RateLimitError`           | 429                                           |
| `ServerError`              | 5xx                                           |
| `CosmonerTimeoutError`     | Request exceeded `timeout`                    |
| `CosmonerConnectionError`  | DNS, TCP, TLS or socket failure               |
