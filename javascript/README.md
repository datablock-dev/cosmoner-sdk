# @cosmoner/sdk

Official Node.js SDK for [Cosmoner](https://cosmoner.com), the cloud platform
for apps, databases, storage, domains and email. Full documentation is at
<https://cosmoner.com/docs/sdk>.

## Installation

```bash
npm install @cosmoner/sdk
```

## Usage

```typescript
import { Cosmoner } from "@cosmoner/sdk";

const client = new Cosmoner({
  apiKey: "your-api-key",
  projectId: "your-project-id",
});

// Send to a single recipient
const result = await client.email.send({
  credentialId: "your-credential-id",
  to: "recipient@example.com",
  subject: "Hello from Cosmoner",
  html: "<h1>Hello!</h1><p>This is a test email.</p>",
});

console.log(result.data.messageId);

// Send to multiple recipients (up to 50)
await client.email.send({
  credentialId: "your-credential-id",
  to: ["alice@example.com", "bob@example.com"],
  subject: "Team Update",
  text: "Plain text email body",
  replyTo: "noreply@yourdomain.com",
});
```

## Configuration

| Option       | Required | Default                    | Description                                        |
| ------------ | -------- | -------------------------- | -------------------------------------------------- |
| `apiKey`     | Yes      | —                          | Your Cosmoner API key                              |
| `projectId`  | No       | —                          | Default project; can also be passed per call       |
| `baseUrl`    | No       | `https://api.cosmoner.com` | API base URL override                              |
| `timeout`    | No       | `30000`                    | Per-request timeout in milliseconds                |
| `maxRetries` | No       | `2`                        | Retries for transient failures (see [Retries](#retries)) |

`projectId` is optional so one client can span projects. Pass it per call to
override the default:

```typescript
const client = new Cosmoner({ apiKey: "your-api-key" });

await client.email.send({ projectId: "proj-2", credentialId: "...", to: "...", subject: "...", text: "..." });
```

## Retries

Transient failures are retried automatically with exponential backoff and full
jitter, honouring `Retry-After` when the API sends it.

- **429** is always retried — the request was rejected before it was processed,
  so replaying it cannot duplicate a side effect.
- **Timeouts and 5xx** are retried only for idempotent methods. A write such as
  `email.send` is *not* replayed, because the API may have completed the send
  before failing to answer. `sms.send` is the exception: the API collapses a
  repeated idempotency key, so it is retried (see [SMS](#sms)).

Set `maxRetries: 0` to disable retries entirely.

## Email

### `client.email.send(params)`

Takes either raw content — a `subject` with `html`, `text` or both — or a
stored `template`, which supplies all three. The two forms are a union type, so
TypeScript refuses a call that mixes them, and the client rejects one at
runtime before sending anything.

| Parameter      | Type                 | Required | Description                          |
| -------------- | -------------------- | -------- | ------------------------------------ |
| `credentialId` | `string`             | Yes      | SMTP credential ID                   |
| `to`           | `string \| string[]` | Yes      | Recipient(s), max 50                 |
| `subject`      | `string`             | Yes*     | Email subject line                   |
| `html`         | `string`             | No*      | HTML body                            |
| `text`         | `string`             | No*      | Plain text body                      |
| `template`     | `EmailTemplateRef`   | No*      | A stored template to send instead    |
| `replyTo`      | `string \| string[]` | No       | Reply-to address(es), max 5          |
| `projectId`    | `string`             | No       | Overrides the client-level project   |

\* Pass `subject` with at least one of `html` or `text`, or pass `template`
and none of the three.

`template` is `{ id, version?, variables? }`: `id` is the template's id or its
alias, `version` a positive integer (the published version when left out), and
`variables` the values for the variables the template declares. The response
names what was rendered under `data.template` (`id`, `alias`, `version`).

```typescript
const { data } = await client.email.send({
  credentialId: "your-credential-id",
  to: "recipient@example.com",
  template: { id: "welcome", variables: { name: "Ada" } },
});

console.log(data.messageId, data.template?.version);
```

Sending a template needs an API key with `email-templates:read` as well as
`email:write`. The API answers 404 for an unknown template or version, 409
(`EMAIL_TEMPLATE_NOT_PUBLISHED`) when no version has been published, 422 when
the variables do not match what the template declares or rendering hits a
limit, and 503 when the template is briefly unavailable.

## SMS

Text messages sent from a project's prepaid balance, under a sender name the
project has had approved.

```typescript
const { data } = await client.sms.send({
  from: "Acme",
  to: "+46701234567",
  message: "Your order has shipped.",
  idempotencyKey: `order-${orderId}-shipped`,
});

console.log(data.message.status, data.balance);
```

| Method | Description |
| --- | --- |
| `account()` | Balance, auto top-up, daily part limit and usage, and the price of a part per destination |
| `send({ from, to, message, idempotencyKey? })` | Sends one SMS; `to` is E.164. Longer texts go as up to six parts, each charged |
| `listMessages({ limit?, cursor? })`, `getMessage(messageId)` | The message log, newest first, with each message's delivery `status` |
| `listSenders()` | The project's sender names, at every stage of review |
| `createSender({ name, purpose })` | Asks for a sender name; only an `APPROVED` one can send |
| `requestSenderReview(senderId, { message })` | Asks a person to review a name that was rejected automatically |
| `deleteSender(senderId)` | Removes a pending or approved name; a rejected one stays (409) |
| `listTopUps({ limit?, cursor? })` | Top-ups, newest first |
| `previewTopUp({ amount })` | What buying `amount` would charge: tax, account credit, and the card charge |
| `createTopUp({ amount })` | Buys credit now; `PAID`, or `PENDING` with a `paymentUrl` when the card asks for confirmation |
| `setAutoTopUp({ enabled, threshold?, amount? })` | Buys `amount` whenever a send leaves the balance below `threshold` |

Every method also takes `projectId`. The lists page with the previous page's
`nextCursor` as `cursor`.

Reads need `sms:read`, and sending and managing senders `sms:write`. Buying
credit charges the project's card, so `createTopUp` and `setAutoTopUp` need
`billing:write` and `previewTopUp` needs `billing:read`. Amounts are whole minor units
(öre or cents) of the project's billing currency, before VAT. Every SMS route
answers 404 while SMS is not enabled for the project.

Sending is paid for from the prepaid balance before the message goes out: 402
when the balance cannot cover it, 403 when the sender is not approved or SMS is
suspended, 422 when the number is not a mobile number in a country on sale, and
429 once the project's daily part limit is reached.

`send` is the one write the client retries after a timeout or 5xx. Each send
carries an `Idempotency-Key`, reused across retries, and the API answers a
repeat with the message it already sent instead of sending and charging again.
Pass your own key (`idempotencyKey`) to make a send safe to repeat across calls or
processes; reusing one for a different message is a 409
(`SMS_IDEMPOTENCY_MISMATCH`). `createTopUp` is not retried, since the charge
may have gone through: check `listTopUps()` before trying again.

## Apps

```ts
const { data: apps } = await client.apps.list();
const web = apps.find((app) => app.name === "web")!;

const { data: started } = await client.apps.deploy(web.id, { tag: "v2" });
const finished = await client.apps.waitForDeployment(web.id, started.id);

if (finished.phase !== "ACTIVE") throw new Error(finished.error ?? finished.phase);
```

### `client.apps.deploy(appId, params?)`

Starts deploying an image app — one that runs an image from a Cosmoner registry
— and returns the deployment without waiting. Apps built from a repository are
refused. Needs an API key with `apps:write`.

| Parameter   | Type     | Required | Description                                           |
| ----------- | -------- | -------- | ----------------------------------------------------- |
| `tag`       | `string` | No       | Tag to deploy from the app's repository               |
| `digest`    | `string` | No       | Exact image, `sha256:<64 hex characters>`             |
| `projectId` | `string` | No       | Overrides the client-level project                    |

Pass `tag` or `digest`, not both. With neither, the image the app already names
is pulled again.

### `client.apps.waitForDeployment(appId, deploymentId, params?)`

Polls until the deployment finishes and resolves with it in its final phase —
`ACTIVE`, `ERROR`, `CANCELED` or `SUPERSEDED`. It rejects only when a request
fails or `timeout` (default 10 minutes) passes; the deployment carries on either
way. `interval` defaults to 3 seconds, and `onPoll` is called with every result.
Needs `apps:read`.

`client.apps.list()` and `client.apps.getDeployment(appId, deploymentId)` are
the single calls underneath.

### `client.apps.listDeployments(appId, params?)` and `client.apps.rollback(appId, deploymentId, params?)`

`listDeployments` returns the app's twenty most recent deployments, newest
first. Each also carries `current`, whether its image is the one the app runs
now, and `rollbackable`, whether the app can go back to it. Needs `apps:read`.

`rollback` puts the app back on the image an earlier deployment ran, without
building, and returns the new deployment without waiting. It works for apps
built from a repository as well as image apps. Only the image goes back: the app
keeps its current environment variables and settings. Needs `apps:write`.

```ts
const { data: history } = await client.apps.listDeployments(appId);
const previous = history.find((d) => d.rollbackable);
if (previous) {
  const { data: rollback } = await client.apps.rollback(appId, previous.id);
  await client.apps.waitForDeployment(appId, rollback.id);
}
```

## Hosting

Reads a project's shared hosting sites and where to reach their files. Needs an
API key with `hosting:read`.

```ts
const { data: sites } = await client.hosting.list();
const { data: access } = await client.hosting.access(sites[0].id);
// access.username, access.host, access.sftp.port, access.ssh.{port,enabled}
```

`client.hosting.get(siteId, { credentials: true })` also returns the site's
`sftpPassword`. It needs no scope beyond `hosting:read`, so guard the key
accordingly.

### Site image, PHP version and email

A site runs one exact build of the site image and never changes build on its
own, except for a fix to a critical or known-exploited vulnerability, which is
applied during the night after `forcedUpdate.deadline`.

```ts
const { data: image } = await client.hosting.image(siteId);
// image.current.tag, image.update (null when up to date), image.forcedUpdate,
// image.rollback (with `until`), image.php.{version, securitySupportEnds, offered}

if (image.update) await client.hosting.updateImage(siteId);
await client.hosting.rollbackImage(siteId); // within 7 days of the last change
await client.hosting.setPhpVersion(siteId, { phpVersion: image.php.offered[0] });
```

`updateImage`, `rollbackImage` and `setPhpVersion` restart the site before
they answer, and each returns the image status afterwards. Only the versions in
`php.offered` are accepted; the API owns that list, so the SDK does not check
it. They need `hosting:write`.

```ts
const { data: mail } = await client.hosting.mail(siteId);
// mail.enabled, mail.fromAddress, mail.domains — the verified email domains it can send from
await client.hosting.enableMail(siteId, { emailDomainId: mail.domains[0].id, localPart: "wordpress" });
await client.hosting.disableMail(siteId);
```

`enableMail` lets the site's PHP `mail()` send as `<localPart>@<domain>`
through a new SMTP credential, and every email it sends is billed on the
project's email plan. `enableMail` and `disableMail` need `email:write` as well
as `hosting:write`.

```ts
const { data: domains } = await client.hosting.domains(siteId);
const { data: attached } = await client.hosting.attachDomain(siteId, { hostname: "shop.example.com" });
// attached.dnsRecordsCreated — true when Cosmoner runs the domain's DNS and added attached.instructions
await client.hosting.updateDomain(siteId, attached.domainId, { kind: "REDIRECT", redirectTarget: "https://example.com" });
await client.hosting.detachDomain(siteId, attached.domainId);
```

A site can be paid by the year: `create({ siteName, billingInterval: "YEAR" })`
charges a year of the tier upfront, for less than twelve monthly payments, and
`preview` with the same `billingInterval` quotes it, with `yearly` and
`renewsAt`. Extra storage and backups stay monthly. The year is not
refunded, and a year-paid site renews unless its renewal is turned off:

```ts
await client.hosting.setRenewal(siteId, { renew: false }); // deleted when the paid year ends
await client.hosting.setRenewal(siteId, { renew: true }); // renews again
```

A site's `billingInterval`, `paidUntil` and `renewalCancelledAt` say where it
stands. `setRenewal` answers 400 for a site paid monthly and needs
`hosting:write`.

`attachDomain` takes one of the project's verified domains, or a subdomain of
one; anything else is refused with a 422. A website is served from
`<hostname>/public_html` unless `path` names another folder. `updateDomain`
replaces the whole behaviour, so `{ kind: "SITE" }` alone moves it back to its
default folder. These need `hosting:write`; `domains` needs `hosting:read`.

## Resource namespaces

Each of these works on one kind of resource and returns the API envelope.
Every method takes `{ projectId }` to override the client default, except
`projects`, which reads across the account and never uses the default project.
A method taking an id rejects an empty one before sending anything.

| Namespace | Read | Change |
| --- | --- | --- |
| `projects` | `list()`, `get(project)` — by id or slug | `update(project, { name })`, `delete(project)` |
| `apps` | `get(appId)`, `logs(appId, { type: "BUILD" \| "RUN" })`, alongside `list()` and the deploy methods | `update(appId, changes)`, `delete(appId)` |
| `servers` | `list()`, `get(serverId)` — adds the installed `sshKeys` | `update(serverId, { name })`, `powerOn(serverId)`, `powerOff(serverId)`, `reboot(serverId)`, `delete(serverId)` |
| `sshKeys` | `list()` | `create({ name, publicKey })`, `delete(sshKeyId)` |
| `databases` | `list()` (every kind), `listDedicated()`, `getDedicated(databaseId)`, `listShared()`, `getShared(tenantId)` | `rotateSharedPassword(tenantId)`, `deleteDedicated(databaseId)`, `deleteShared(tenantId)` |
| `redis` | `list()`, `get(redisId)` | `delete(redisId)` |
| `domains` | `list()`, `get(domain)` — by id or name, such as `example.com` | `create(name)`, `verify(domain)`, `delete(domain)` |
| `buckets` | `list()` — there is no single-bucket read | `delete(bucketId)` |
| `registries` | `list()`, `get(registryId)` | `delete(registryId)` |
| `iam` | `list()`, `get(iamUserName)` — the list holds `credentials` plus partial-failure `errors` | `delete(iamUserName)` |
| `members` | `list()` — members and pending invitations | |
| `invoices` | `list({ status, createdGte, createdLte, limit, startingAfter })` — one page, newest first; `export({ status, createdGte, createdLte })` — every match, up to 1,000; `get(invoiceId)` — each with `invoicePdfUrl`. Needs `billing:read` | |
| `email` | `listDomains()`, `getDomain(emailDomainId)`, `limits()`, alongside `send()` | `createDomain({ domainId })`, `createExternalDomain({ domainName })`, `verifyDomain(emailDomainId)`, `deleteDomain(emailDomainId)` |

Two of these return a credential, and each needs only the namespace's read
scope, so guard keys that carry it: `databases.getDedicated` always includes
`connectionUri`, a full connection URI with the password, and `redis.get`
always includes the plaintext `password`.

### Ordering paid resources

`servers.create`, `redis.create`, `databases.createDedicated`,
`buckets.create`, `registries.create`, `hosting.create`, `apps.create` and
`apps.resize` charge the project's saved card at once, and are refused with a
402 before anything is created when the project cannot be billed. Each has a
`preview` (`previewDedicated`, `resizePreview`) that returns the price first:
`monthly` is exact, `dueToday` an estimate once the project has a
subscription. `client.catalog` lists the sizes, plans and regions to order
with, and needs no project. An app is ordered in two calls: `createDraft`
saves what it should be, for free, and `create` turns the draft into a billed
app.

Deletes are permanent, and a delete of a billed resource stops its billing.
`apps.update` changes settings only, for free; it leaves environment variables
to the deployment file. `domains.create` adds a domain you already own: publish
the returned `verificationRecord`, then call `verify`. Deleting an SSH key
leaves it on servers it was already installed on — `stillAuthorisedOn` counts
them.

Power actions are asynchronous: the server reads `PROVISIONING` until the
action settles, so read it again to see the outcome. `powerOff` cuts the power
outright, and a stopped server is still billed. `projects.delete` is refused
with 409 while the project still holds resources. `email.createDomain` sets up
a domain already in the project, `createExternalDomain` one whose DNS is hosted
elsewhere; publish the returned `dnsRecords`, then call `verifyDomain`, whose
first success puts the project's email plan on its subscription.
`databases.rotateSharedPassword` returns the new password this once, and the
old one stops working at once.

## Secrets

Stores the values a deployment file refers to with `from_secret`. Needs an API
key with `secrets:read`, and `secrets:write` to change anything.

```ts
const { data: secret } = await client.secrets.create({
  name: "DB_PASSWORD",
  value: "hunter2",
  environment: "production",
});
secret.value; // "hunter2" — returned here and nowhere else
secret.maskedValue; // "hu••••r2", safe to display

const { data: secrets } = await client.secrets.list({ environment: "production" });
// name, environment, version, who changed it and when — never the value
```

A secret's value is encrypted at rest and returned exactly once, by the call
that sets it. `list()` and `get()` describe a secret without its value, and no
route decrypts one, so a lost value is replaced rather than recovered.

`update(id, { value })` replaces a value and bumps `version`; `delete(id)`
removes it; `usage()` reports how many secrets the project holds and may hold;
`audit(id)` reads who changed it and when.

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

```ts
await client.variables.create({ name: "LOG_LEVEL", value: "debug" });
const { data: variables } = await client.variables.list();
variables[0].value; // "debug" — returned in full on every read
```

That is the difference between the two resources, not an oversight: anything
worth hiding belongs in `client.secrets`. `update()` here takes a value, a
description, or both.

## Deployment files

Validates a `.cosmoner/deployment.yaml` — the file you commit to describe how a
repository deploys — without an API key or a network call.

```typescript
import { validateDeployment } from "@cosmoner/sdk";
import { readFileSync } from "node:fs";

const { valid, issues, template } = validateDeployment(
  readFileSync(".cosmoner/deployment.yaml", "utf8")
);

for (const issue of issues) {
  console.log(`${issue.severity} ${issue.path}: ${issue.message}`);
}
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

### `validateDeployment(source, options?)`

| Parameter | Type | |
| --- | --- | --- |
| `source` | `string` | The file as written — raw text, not a parsed object. |
| `options.strict` | `boolean` | Treat warnings as errors. Defaults to `false`. |

Returns `{ valid, issues, template }`. `validateDeploymentDocument(document,
options?)` is the same check over an already-parsed object, for a file that was
generated rather than read from disk.

`DEPLOYMENT_FILE_PATHS` lists the locations the platform checks, in the order it
checks them, and `APP_SCHEMA_URL` is the published JSON Schema an editor can be
pointed at.

## Error Handling

Every failure throws a subclass of `CosmonerError`, so you can catch broadly or
narrowly:

```typescript
import { Cosmoner, CosmonerError, RateLimitError } from "@cosmoner/sdk";

try {
  await client.email.send({ ... });
} catch (err) {
  if (err instanceof RateLimitError) {
    console.error(err.retryAfter); // seconds, when the API supplies it
  } else if (err instanceof CosmonerError) {
    console.error(err.code);    // e.g. "INSUFFICIENT_SCOPE"
    console.error(err.status);  // e.g. 403
    console.error(err.details); // field-level validation errors, when present
    console.error(err.docsUrl); // page explaining the fix, when the API links one
    console.error(err.message); // Human-readable message
  }
}
```

| Error                     | Thrown on                                     |
| ------------------------- | --------------------------------------------- |
| `ValidationError`         | 400, 422                                      |
| `AuthenticationError`     | 401                                           |
| `InsufficientScopeError`  | 403 — API key is missing a `resource:action`  |
| `NotFoundError`           | 404                                           |
| `ConflictError`           | 409                                           |
| `RateLimitError`          | 429                                           |
| `ServerError`             | 5xx                                           |
| `CosmonerTimeoutError`    | Request exceeded `timeout`                    |
| `CosmonerConnectionError` | DNS, TCP, TLS or socket failure               |
