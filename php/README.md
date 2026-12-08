# cosmoner/sdk

Official PHP SDK for [Cosmoner](https://cosmoner.com), the cloud platform
for apps, databases, storage, domains and email. Full documentation is at
<https://cosmoner.com/docs/sdk>.

## Installation

```bash
composer require cosmoner/sdk
```

## Usage

```php
use Cosmoner\Sdk\Cosmoner;

$client = new Cosmoner(
    apiKey: 'your-api-key',
    projectId: 'your-project-id',
);

// Send to a single recipient
$result = $client->email->send(
    credentialId: 'your-credential-id',
    to: 'recipient@example.com',
    subject: 'Hello from Cosmoner',
    html: '<h1>Hello!</h1><p>This is a test email.</p>',
);

echo $result['data']['messageId'];

// Send to multiple recipients (up to 50)
$client->email->send(
    credentialId: 'your-credential-id',
    to: ['alice@example.com', 'bob@example.com'],
    subject: 'Team Update',
    text: 'Plain text email body',
    replyTo: 'noreply@yourdomain.com',
);
```

## Configuration

| Parameter    | Required | Default                    | Description                                        |
| ------------ | -------- | -------------------------- | -------------------------------------------------- |
| `apiKey`     | Yes      | —                          | Your Cosmoner API key                              |
| `projectId`  | No       | —                          | Default project; can also be passed per call       |
| `baseUrl`    | No       | `https://api.cosmoner.com` | API base URL override                              |
| `timeout`    | No       | `30.0`                     | Per-request timeout in seconds                     |
| `maxRetries` | No       | `2`                        | Retries for transient failures (see [Retries](#retries)) |
| `httpClient` | No       | `CurlHttpClient`           | Custom `HttpClient` implementation                 |

`projectId` is optional so one client can span projects. Pass it per call to
override the default:

```php
$client = new Cosmoner(apiKey: 'your-api-key');

$client->email->send(
    credentialId: '...',
    to: '...',
    subject: '...',
    text: '...',
    projectId: 'proj-2',
);
```

## Retries

Transient failures are retried automatically with exponential backoff and full
jitter, honouring `Retry-After` when the API sends it.

- **429** is always retried — the request was rejected before it was processed,
  so replaying it cannot duplicate a side effect.
- **Timeouts and 5xx** are retried only for idempotent methods. A write such as
  `email->send()` is *not* replayed, because the API may have completed the send
  before failing to answer. `sms->send()` is the exception: the API collapses a
  repeated idempotency key, so it is retried (see [SMS](#sms)).

Set `maxRetries: 0` to disable retries entirely.

## Custom HTTP client

Requests go through the `HttpClient` interface, backed by ext-curl by default.
Supply your own to plug in a PSR-18 client, add logging, or stub HTTP in tests:

```php
use Cosmoner\Sdk\Cosmoner;
use Cosmoner\Sdk\HttpClient;
use Cosmoner\Sdk\HttpResponse;

final class MyHttpClient implements HttpClient
{
    public function send(string $method, string $url, array $headers, ?string $body, float $timeout): HttpResponse
    {
        // ...
    }
}

$client = new Cosmoner(apiKey: 'your-api-key', httpClient: new MyHttpClient());
```

## Email

### `$client->email->send(...)`

Takes either raw content — a `subject` with `html`, `text` or both — or a
stored `template`, which supplies all three. Mixing the two throws
`InvalidArgumentException` before anything is sent.

| Parameter      | Type                     | Required | Description                          |
| -------------- | ------------------------ | -------- | ------------------------------------ |
| `credentialId` | `string`                 | Yes      | SMTP credential ID                   |
| `to`           | `string \| string[]`     | Yes      | Recipient(s), max 50                 |
| `subject`      | `string \| null`         | Yes*     | Email subject line                   |
| `html`         | `string \| null`         | No*      | HTML body                            |
| `text`         | `string \| null`         | No*      | Plain text body                      |
| `replyTo`      | `string \| string[]`     | No       | Reply-to address(es), max 5          |
| `projectId`    | `string \| null`         | No       | Overrides the client-level project   |
| `template`     | `array \| null`          | No*      | A stored template to send instead    |

\* Pass `subject` with at least one of `html` or `text`, or pass `template`
and none of the three.

`template` is `['id' => …, 'version' => …, 'variables' => […]]`: `id` is the
template's id or its alias, `version` a positive integer (the published version
when left out), and `variables` the values for the variables the template
declares. Pass it by name:

```php
$result = $client->email->send(
    credentialId: 'your-credential-id',
    to: 'recipient@example.com',
    template: ['id' => 'welcome', 'variables' => ['name' => 'Ada']],
);

echo $result['data']['messageId'], ' ', $result['data']['template']['version'];
```

A template send's response names what was rendered under `data.template`
(`id`, `alias`, `version`). It needs an API key with `email-templates:read` as
well as `email:write`. The API answers 404 for an unknown template or version,
409 (`EMAIL_TEMPLATE_NOT_PUBLISHED`) when no version has been published, 422
when the variables do not match what the template declares or rendering hits a
limit, and 503 when the template is briefly unavailable.

## SMS

Text messages sent from a project's prepaid balance, under a sender name the
project has had approved.

```php
$sent = $client->sms->send(
    from: 'Acme',
    to: '+46701234567',
    message: 'Your order has shipped.',
    idempotencyKey: "order-{$orderId}-shipped",
);

echo $sent['data']['message']['status'], ' ', $sent['data']['balance'];
```

| Method | Description |
| --- | --- |
| `account()` | Balance, auto top-up, daily part limit and usage, and the price of a part per destination |
| `send($from, $to, $message, idempotencyKey:)` | Sends one SMS; `$to` is E.164. Longer texts go as up to six parts, each charged |
| `listMessages(limit:, cursor:)`, `getMessage($messageId)` | The message log, newest first, with each message's delivery `status` |
| `listSenders()` | The project's sender names, at every stage of review |
| `createSender($name, $purpose)` | Asks for a sender name; only an `APPROVED` one can send |
| `requestSenderReview($senderId, $message)` | Asks a person to review a name that was rejected automatically |
| `deleteSender($senderId)` | Removes a pending or approved name; a rejected one stays (409) |
| `listTopUps(limit:, cursor:)` | Top-ups, newest first |
| `previewTopUp($amount)` | What buying `$amount` would charge: tax, account credit, and the card charge |
| `createTopUp($amount)` | Buys credit now; `PAID`, or `PENDING` with a `paymentUrl` when the card asks for confirmation |
| `setAutoTopUp($enabled, threshold:, amount:)` | Buys `amount` whenever a send leaves the balance below `threshold` |

Every method also takes a trailing `$projectId`. The lists page with the
previous page's `nextCursor` as `cursor`.

Reads need `sms:read`, and sending and managing senders `sms:write`. Buying
credit charges the project's card, so `createTopUp()` and `setAutoTopUp()` need
`billing:write` and `previewTopUp()` needs `billing:read`. Amounts are whole minor units
(öre or cents) of the project's billing currency, before VAT. Every SMS route
answers 404 while SMS is not enabled for the project.

Sending is paid for from the prepaid balance before the message goes out: 402
when the balance cannot cover it, 403 when the sender is not approved or SMS is
suspended, 422 when the number is not a mobile number in a country on sale, and
429 once the project's daily part limit is reached.

`send` is the one write the client retries after a timeout or 5xx. Each send
carries an `Idempotency-Key`, reused across retries, and the API answers a
repeat with the message it already sent instead of sending and charging again.
Pass your own key (`idempotencyKey:`) to make a send safe to repeat across calls or
processes; reusing one for a different message is a 409
(`SMS_IDEMPOTENCY_MISMATCH`). `createTopUp()` is not retried, since the charge
may have gone through: check `listTopUps()` before trying again.

## Apps

Rolls an image app onto a new image and waits for the result — the step a CI
job runs after pushing to a Cosmoner registry.

```php
$apps = $client->apps->list()['data'];

$deployment = $client->apps->deploy('app-id', tag: 'v2')['data'];

$final = $client->apps->waitForDeployment(
    'app-id',
    $deployment['id'],
    onPoll: fn (array $d) => print("{$d['phase']}\n"),
);

if ($final['phase'] !== 'ACTIVE') {
    exit(1);
}
```

`waitForDeployment()` returns for every finished phase (`ACTIVE`, `ERROR`,
`CANCELED`, `SUPERSEDED`), so check `phase`. It throws only when a request fails
or the timeout passes, and the deployment keeps going server-side either way.

### `$client->apps->deploy(...)`

| Parameter   | Type             | Required | Description                                        |
| ----------- | ---------------- | -------- | -------------------------------------------------- |
| `appId`     | `string`         | Yes      | The image app to deploy                            |
| `tag`       | `string \| null` | No*      | Tag to deploy from the repository the app pulls from |
| `digest`    | `string \| null` | No*      | `sha256:` followed by 64 hex characters            |
| `projectId` | `string \| null` | No       | Overrides the client-level project                 |

\* Pass `tag` or `digest`, not both. Pass neither to re-resolve the image the
app already names.

### `$client->apps->waitForDeployment(...)`

| Parameter      | Type                | Required | Description                                  |
| -------------- | ------------------- | -------- | -------------------------------------------- |
| `appId`        | `string`            | Yes      | The app the deployment belongs to            |
| `deploymentId` | `string`            | Yes      | `id` returned by `deploy()`                  |
| `interval`     | `float`             | No       | Seconds between polls. Defaults to `3.0`     |
| `timeout`      | `float`             | No       | Seconds to wait in total. Defaults to `600.0` |
| `onPoll`       | `callable \| null`  | No       | Called with every poll result, including the last |
| `projectId`    | `string \| null`    | No       | Overrides the client-level project           |

`$client->apps->getDeployment($appId, $deploymentId)` fetches a single poll's
worth of state.

### `$client->apps->listDeployments(...)` and `$client->apps->rollback(...)`

`listDeployments($appId)` returns the app's twenty most recent deployments,
newest first. Each also carries `current`, whether its image is the one the app
runs now, and `rollbackable`, whether the app can go back to it.

`rollback($appId, $deploymentId)` puts the app back on the image that deployment
ran, without building, and returns the new deployment without waiting. It works
for apps built from a repository as well as image apps. Only the image goes
back: the app keeps its current environment variables and settings.

```php
$history = $client->apps->listDeployments($appId)['data'];
foreach ($history as $deployment) {
    if ($deployment['rollbackable']) {
        $started = $client->apps->rollback($appId, $deployment['id'])['data'];
        $client->apps->waitForDeployment($appId, $started['id']);
        break;
    }
}
```

## Hosting

Reads a project's shared hosting sites and where to reach their files. Needs an
API key with `hosting:read`.

```php
$sites = $client->hosting->list()['data'];
$access = $client->hosting->access($sites[0]['id'])['data'];
// $access['username'], $access['host'], $access['sftp']['port'], $access['ssh']
```

`$client->hosting->get($siteId, credentials: true)` also returns the site's
`sftpPassword`. It needs no scope beyond `hosting:read`, so guard the key
accordingly.

### Site image, PHP version and email

```php
$image = $client->hosting->image($siteId)['data'];
// $image['current']['tag'], $image['update'] (null when up to date), $image['forcedUpdate'],
// $image['rollback'] (with 'until'), $image['php']['offered']

$client->hosting->updateImage($siteId);
$client->hosting->rollbackImage($siteId); // within 7 days of the last change
$client->hosting->setPhpVersion($siteId, '8.4');

$mail = $client->hosting->mail($siteId)['data'];
$client->hosting->enableMail($siteId, ['emailDomainId' => $mail['domains'][0]['id'], 'localPart' => 'wordpress']);
$client->hosting->disableMail($siteId);

$domains = $client->hosting->domains($siteId)['data'];
$attached = $client->hosting->attachDomain($siteId, ['hostname' => 'shop.example.com'])['data'];
// $attached['dnsRecordsCreated'] — true when Cosmoner runs the domain's DNS and added $attached['instructions']
$client->hosting->updateDomain($siteId, $attached['domainId'], ['kind' => 'PARKED']);
$client->hosting->detachDomain($siteId, $attached['domainId']);
```

`updateImage()`, `rollbackImage()` and `setPhpVersion()` restart the site
before they return, and each returns the image status afterwards. Only the
versions in `php.offered` are accepted; the API owns that list, so the SDK does
not check it. A site never changes build on its own, except for a fix to a
critical or known-exploited vulnerability, applied during the night after
`forcedUpdate.deadline`. These need `hosting:write`.

A site can be paid by the year: `create(['siteName' => 'blog', 'billingInterval' => 'YEAR'])`
charges a year of the tier upfront, for less than twelve monthly payments; extra
storage and backups stay monthly. The year is not refunded.
`setRenewal($siteId, false)` stops the next year, and the site is deleted when
its paid year ends; `setRenewal($siteId, true)` turns renewal back on. It
answers 400 for a site paid monthly and needs `hosting:write`.

`enableMail()` lets the site's PHP `mail()` send as `<localPart>@<domain>`
through a new SMTP credential, and every email it sends is billed on the
project's email plan. `enableMail()` and `disableMail()` need `email:write` as
well as `hosting:write`.

`attachDomain()` takes one of the project's verified domains, or a subdomain of
one; anything else is refused with a 422. A website is served from
`<hostname>/public_html` unless `path` names another folder. `updateDomain()`
replaces the whole behaviour, so `['kind' => 'SITE']` alone moves it back to
its default folder. These need `hosting:write`.

## Reading resources

Each of these reads one kind of resource and returns the API envelope. Every
method takes an optional trailing `$projectId` to override the client default,
except `projects`, which reads across the account and never uses the default
project. A method taking an id throws `InvalidArgumentException` on an empty
one before sending anything.

| Namespace | Methods |
| --- | --- |
| `projects` | `list()`, `get($project)` — by id or slug |
| `catalog` | `serverSizes()`, `serverRegions()`, `serverImages()`, `redisPlans()`, `redisRegions()`, `databases()`, `appSizes()`, `appRegions()` — what can be ordered; account-wide, so it never uses the default project |
| `apps` | `get($appId)`, `logs($appId, 'BUILD' \| 'RUN')`, alongside `list()` and the deploy methods |
| `servers` | `list()`, `get($serverId)` — adds the installed `sshKeys` |
| `sshKeys` | `list()` |
| `databases` | `list()` (every kind), `listDedicated()`, `getDedicated($databaseId)`, `listShared()`, `getShared($tenantId)` |
| `redis` | `list()`, `get($redisId)` |
| `domains` | `list()`, `get($domain)` — by id or name, such as `example.com` |
| `buckets` | `list()` — there is no single-bucket read |
| `registries` | `list()`, `get($registryId)` |
| `iam` | `list()`, `get($iamUserName)` — the list holds `credentials` plus partial-failure `errors` |
| `members` | `list()` — members and pending invitations |
| `invoices` | `list(status:, createdGte:, createdLte:, limit:, startingAfter:)` — one page, newest first, every argument optional; `export(status:, createdGte:, createdLte:)` — every match, up to 1,000; `get($invoiceId)` — each with `invoicePdfUrl`. Needs `billing:read` |
| `email` | `listDomains()`, `getDomain($emailDomainId)`, `limits()` — plan, sending limits and usage, alongside `send()` |

Two of these return a credential, and each needs only the namespace's read
scope, so guard keys that carry it: `databases->getDedicated` always includes
`connectionUri`, a full connection URI with the password, and `redis->get`
always includes the plaintext `password`.

## Changing and deleting resources

These take the same optional trailing `$projectId`, and throw
`InvalidArgumentException` on an empty id or name before sending anything.
Every delete is permanent.

| Namespace | Methods |
| --- | --- |
| `apps` | `update($appId, $changes)`, `delete($appId)` |
| `sshKeys` | `create($name, $publicKey)`, `generate($name)`, `delete($sshKeyId)` |
| `domains` | `create($name)`, `verify($domain)`, `delete($domain)` — by id or name |
| `redis` | `delete($redisId)` |
| `projects` | `update($project, ['name' => …])`, `delete($project)` — by id or slug; never the default project |
| `databases` | `deleteDedicated($databaseId)`, `deleteShared($tenantId)`, `rotateSharedPassword($tenantId)` |
| `servers` | `update($serverId, ['name' => …])`, `powerOn($serverId)`, `powerOff($serverId)`, `reboot($serverId)`, `delete($serverId)` |
| `buckets` | `delete($bucketId)` — with every object in it and its access credentials |
| `registries` | `delete($registryId)` — with every repository and image in it |
| `hosting` | `updateImage($siteId)`, `rollbackImage($siteId)`, `setPhpVersion($siteId, $phpVersion)`, `setRenewal($siteId, $renew)`, `enableMail($siteId, ['emailDomainId' => …, 'localPart' => …])`, `disableMail($siteId)`, `attachDomain($siteId, ['hostname' => …])`, `updateDomain($siteId, $domainId, [...])`, `detachDomain($siteId, $domainId)`, `delete($siteId)` |
| `email` | `createDomain($domainId)`, `createExternalDomain($domainName)`, `verifyDomain($emailDomainId)`, `createCredential($emailDomainId, ['label' => …, 'fromAddress' => …])`, `deleteCredential($emailDomainId, $credentialId)` — returns nothing, `deleteDomain($emailDomainId)` — returns nothing |
| `iam` | `create(['label' => …, 'storage' => […], 'registry' => […]])`, `delete($iamUserName)` — returns nothing |

`apps->update()` sends only the keys in `$changes`, under the API's camelCase
names: `name`, `buildCommand`, `runCommand`, `outputDir`, `publicPort`,
`internalPort`, `autoDeploy`, `imageDeployPolicy` (`TAG`, `NEWEST` or
`MANUAL`) and `instances`. A key set to `null` clears that setting.

```php
$client->apps->update('app-id', ['instances' => 2, 'outputDir' => null]);
```

`domains->create()` adds a domain you already own as `EXTERNAL`; publish the
returned `verificationRecord` as a TXT record, then call `verify()`. Deleting a
domain an app or email domain still uses fails with `ConflictError`.

`sshKeys->delete()` does not remove the key from servers it was already
installed on; `stillAuthorisedOn` in the response counts them.

Four of these return a credential **exactly once** — the API keeps only a
hash or nothing at all, and no later read returns it, so store it now:

| Method | Credential |
| --- | --- |
| `iam->create()` | `secretAccessKey` |
| `email->createCredential()` | `smtpPassword` |
| `databases->rotateSharedPassword()` | `password`, and the `connectionUri` carrying it — the old password stops working at once |
| `sshKeys->generate()` | `privateKey` — RSA 4096 in PEM (PKCS#1, `-----BEGIN RSA PRIVATE KEY-----`) |

`iam->create()` takes a `label` of 1–20 characters and at least one of
`storage` (`['access' => 'read' | 'write', 'bucketIds' => […]]`) and `registry`
(`['access' => 'pull' | 'push', 'repositoryIds' => […]]`). Leaving out the id
list, or passing an empty one, grants every bucket or repository, including
ones created later. As with `$params` elsewhere, a key the method does not take
throws `InvalidArgumentException` before anything is sent.

```php
$key = $client->iam->create([
    'label' => 'ci',
    'storage' => ['access' => 'write', 'bucketIds' => ['bucket-id']],
])['data'];
// $key['accessKeyId'], $key['secretAccessKey'] — the secret is never returned again
```

`email->createCredential()` sends from `fromAddress`, which must be an address
on the email domain. Deleting a credential stops anything still sending with it.

`servers->update()` renames a server; the name is 1–63 lowercase letters,
digits and hyphens. `powerOn()`, `powerOff()` and `reboot()` are asynchronous:
each returns the server `PROVISIONING` while the action runs, so read it with
`get()` to see where it settles. `powerOff()` is a hard power cut, like pulling
the plug. A server still being provisioned, already running (`powerOn()`) or
not running (`powerOff()`, `reboot()`) is refused with `ConflictError`.

`projects->update()` takes a `name` of 1–100 characters and needs an owner or
admin; a name the caller already uses fails with `ConflictError`.
`projects->delete()` needs the owner, is irreversible, and fails with
`ConflictError` while the project still holds servers, apps, databases or any
other resource — delete those first.

`email->createDomain()` sets up email on a domain already in the project, by
its id from `domains`. `createExternalDomain()` takes the name of a domain whose
DNS is managed elsewhere and adds it to the project as `PENDING`; a domain the
project already has fails with `ConflictError`, so use `createDomain()` for it.
Either returns the email domain with the `dnsRecords` to publish; then call
`verifyDomain()`, which checks each record and turns the domain `ACTIVE` once
all of them resolve. The first activation puts the project's email plan on its
subscription, so a project that cannot be billed is refused with a 402.

## Ordering paid resources

These take the same optional trailing `$projectId`. Methods with several fields
take them as one `$params` array; optional keys left out, or set to `null`, are
not sent. An empty required field, or a key the method does not take, throws
`InvalidArgumentException` before anything is sent.

| Namespace | Price first | Order |
| --- | --- | --- |
| `servers` | `preview(['size' => …, 'provider' => …])` | `create(['name', 'size', 'region', 'image', 'sshKeyIds', 'provider'])` |
| `redis` | `preview($plan)` | `create(['name', 'plan', 'region', 'persistence'])` |
| `databases` | `previewDedicated($size)` | `createDedicated(['name', 'size', 'version', 'region', 'engine'])` |
| `buckets` | `preview($tier = 'STARTER')` | `create(['name', 'region', 'tier', 'publicAccess', 'versioning', 'cdnEnabled'])` |
| `registries` | `preview()`, `providers()` | `create(['name', 'region', 'provider'])` |
| `hosting` | `prices()`, `preview(['tier' => …, 'extraStorageGb' => …, 'billingInterval' => …])` | `create(['siteName', 'tier', 'billingInterval', 'phpVersion', 'database', 'extraStorageGb'])` |
| `apps` | `preview($size)` | `createDraft([...])`, then `create(['draftId' => …, 'size' => …])` |
| `apps` | `sizes($appId)`, `resizePreview($appId, $size)` | `resize($appId, $size)` |

Every order, `apps->resize()` included, **charges the project's saved card
immediately** with a prorated invoice. A project that cannot be billed is
refused with a 402 (`ORG_PAYMENT_METHOD_REQUIRED`,
`BILLER_PAYMENT_METHOD_REQUIRED` or `PAYMENT_REQUIRED`) before anything is
created. The 402 arrives as a plain `CosmonerError`; read `$e->errorCode` to
tell the three apart. `catalog` lists the sizes, plans and regions to order
with.

```php
$sizes = $client->catalog->serverSizes()['data'];
$price = $client->servers->preview(['size' => 's-1vcpu-1gb'])['data'];
echo "{$price['monthly']} {$price['currency']}\n"; // 600 USD — minor units, before tax

$client->servers->create(['name' => 'web', 'size' => 's-1vcpu-1gb', 'region' => 'fra1']);
```

A preview returns `subtotal`, `tax`, `creditApplied`, `dueToday`, `monthly`,
`currency` and `nextBillingDate`, every amount an integer in minor units.
`monthly` is exact and excludes tax; `dueToday` is an estimate for a project
that already has a subscription, because the real charge is prorated onto it.
The bucket preview prices the tier fee only, since CDN traffic is metered, and
the registry preview the base fee only, since storage and egress are metered.
`resizePreview()` adds `direction`, `creditBack` and `currentMonthly`.

Server, Redis, dedicated database and bucket orders return `['deployed' => true]`
with no id — list the namespace and match by name. Servers start
`PROVISIONING`, Redis and databases `CREATING`. A registry order returns its
`id`, and an app order its `appId`.

An app is ordered in two calls. `createDraft()` saves what it should be, for
free — a draft expires after 24 hours — and `create()` turns it into a billed
app that starts `DEPLOYING`. `createDraft()` takes `size` and `region` plus any
of `name`, `appType`, `gitProvider`, `gitRepo`, `gitBranch`, `sourceDir`,
`buildStrategy`, `buildCommand`, `runCommand`, `outputDir`, `publicPort`,
`internalPort`, `autoDeploy`, `containerRegistry`, `containerImage`,
`containerPublicPort`, `imageDeployPolicy` and `instances`, and the app gets a
Cosmoner subdomain.

## Secrets

Stores the values a deployment file refers to with `from_secret`. Needs an API
key with `secrets:read`, and `secrets:write` to change anything.

```php
$secret = $client->secrets->create('DB_PASSWORD', 'hunter2', environment: 'production')['data'];
$secret['value'];        // 'hunter2' — returned here and nowhere else
$secret['maskedValue'];  // 'hu••••r2', safe to display

$secrets = $client->secrets->list('production')['data'];
// name, environment, version, who changed it and when — never the value
```

A secret's value is encrypted at rest and returned exactly once, by the call
that sets it. `list()` and `get()` describe a secret without its value, and no
route decrypts one, so a lost value is replaced rather than recovered.

`update($id, $value)` replaces a value and bumps `version`; `delete($id)`
removes it; `usage()` reports how many secrets the project holds and may hold;
`audit($id)` reads who changed it and when.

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

```php
$client->variables->create('LOG_LEVEL', 'debug');
$client->variables->list()['data'][0]['value']; // 'debug' — returned on every read
```

That is the difference between the two resources, not an oversight: anything
worth hiding belongs in `$client->secrets`. `update()` here takes a value, a
description, or both.

## Deployment files

Validates a `.cosmoner/deployment.yaml` — the file you commit to describe how a
repository deploys — without an API key or a network call.

```php
use Cosmoner\Sdk\Deployment;

$result = Deployment::validate(file_get_contents('.cosmoner/deployment.yaml'));

foreach ($result->issues as $issue) {
    echo "{$issue->severity} {$issue->path}: {$issue->message}\n";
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

### `Deployment::validate(string $source, bool $strict = false)`

| Parameter | Type | |
| --- | --- | --- |
| `$source` | `string` | The file as written — raw text, not a parsed value. |
| `$strict` | `bool` | Treat warnings as errors. Defaults to `false`. |

Returns a `DeploymentValidationResult` with `$valid`, `$issues`, `$template`,
and `errors()` / `warnings()` for the two halves of `$issues`.
`Deployment::validateDocument()` is the same check over an already-parsed value.

`Deployment::FILE_PATHS` lists the locations the platform checks, in the order
it checks them, and `Deployment::APP_SCHEMA_URL` is the published JSON Schema an
editor can be pointed at.

## Error Handling

Every failure throws a subclass of `CosmonerError`, so you can catch broadly or
narrowly:

```php
use Cosmoner\Sdk\CosmonerError;
use Cosmoner\Sdk\RateLimitError;

try {
    $client->email->send(...);
} catch (RateLimitError $e) {
    echo $e->retryAfter;   // seconds, when the API supplies it
} catch (CosmonerError $e) {
    echo $e->errorCode;    // e.g. "INSUFFICIENT_SCOPE"
    echo $e->status;       // e.g. 403
    print_r($e->details);  // field-level validation errors, when present
    echo $e->docsUrl;      // page explaining the fix, when the API links one
    echo $e->getMessage(); // Human-readable message
}
```

| Exception                 | Thrown on                                     |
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
