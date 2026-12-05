# cosmoner-sdk

Four packages in one repo: the JavaScript, Python and PHP SDKs for the Cosmoner
API, and the `cosmoner` CLI. They are hand-written and deliberately kept in
step with each other.

## The rule that shapes everything

**A namespace ships in all three languages at once** — JavaScript, Python
(sync *and* async) and PHP. Adding one to a single language is how the three
drift, and the drift is invisible until someone switches languages. The same
goes for a new method on an existing namespace.

The Terraform provider is the one client outside this repo, in
`datablock-dev/terraform-provider-cosmoner`. It is not bound by the rule above —
it manages resources, not endpoints — but a change to an API it already wraps
(a secret, variable, webhook endpoint, SSH key or resource group) may need a
matching change there.

Only wrap endpoints that carry an API-key scope. An endpoint with no scope is
dashboard-only and stays out of the SDKs; `API_KEY_RESOURCES` in the platform
repo is the list.

## Layout

```
javascript/  @cosmoner/sdk      src/services/<name>.ts + colocated <name>.test.ts
python/      cosmoner-sdk       src/cosmoner/<name>.py + tests/test_<name>.py
php/         cosmoner/sdk       src/<Name>Service.php + tests/<Name>ServiceTest.php
cli/         @cosmoner/cli      src/commands/<name>.ts + test/commands/<name>.test.ts
schemas/     vendored copy of the platform's published JSON Schema
conformance/ fixtures every language's deployment validator is held to
```

Tests are colocated in `javascript/`, and in a `tests/` directory everywhere
else — including the CLI, where they live in `cli/test/`, not beside the source.

## Conventions per language

- **JavaScript** — a service class takes `(transport, config)`, builds routes
  through `resolveProjectId`, and validates arguments before touching the
  transport. Every method is `async` even when nothing is awaited, so a bad
  argument rejects instead of throwing synchronously; that is what the
  file-level `eslint-disable require-await` is for. `Envelope<T>` and
  `ProjectScopedParams` are redeclared per service file rather than shared, and
  `ProjectScopedParams` is deliberately not re-exported from `src/index.ts`,
  which is what lets each file own its own.
- **Python** — two classes per module, `XService` and `AsyncXService`, with
  identical bodies apart from `async`/`await`. Shared validation goes in
  module-level `_require_*` helpers so the duplication cannot drift. Responses
  stay `dict[str, Any]`: there are no models for API payloads, and mypy runs
  strict, which is why every method assigns through an annotated local before
  returning.
- **PHP** — services return the decoded envelope as a documented array shape,
  with the inline `/** @var */` before each return that phpstan needs. Value
  objects exist only for the offline deployment validator. Public methods
  first, private helpers last.
- **CLI** — credentials come from the environment (`COSMONER_API_KEY`,
  `COSMONER_PROJECT_ID`, `COSMONER_API_URL`) or the key `cosmoner login`
  saved, and never from a flag, so a key cannot land in shell history or a CI
  log. The environment key always wins over the saved one, and commands build
  their client through `makeClient` in `src/credentials.ts` so that order holds
  everywhere. Exit codes mean one thing each: `0`
  success, `1` the operation failed, `2` the command line itself was wrong
  (`UsageError`). `run()` returns the code rather than calling `process.exit`,
  so tests drive the real entry point.

## Things that will bite you

- **The CLI bundles `javascript/src` directly**, through a `paths` alias in
  `cli/tsconfig.json`, a `resolve.alias` in `cli/vitest.config.mts` and tsup.
  It does not depend on the published package. So a change under `javascript/`
  runs the CLI's checks too and releases a new CLI, and a new namespace is
  usable from the CLI the moment it is exported from `javascript/src/index.ts`.
- **A 204 has no body.** All three transports return early on one
  (`undefined` / `None` / `[]`); an empty body on any *other* successful status
  is still an error, because that means a truncated response. Keep that
  distinction if you touch `decode`.
- **Never hand-edit a version.** Releases run from conventional-commit messages
  (`feat:` → minor) via per-package tags in `.github/workflows/release.yml`.
  JavaScript has a second version location, `javascript/src/version.ts`, which
  CI rewrites — leave it alone.
- **There is no codegen.** `schemas/app-schema.json` is a vendored copy of the
  published schema, used only by the drift tests that check the hand-written
  deployment validators still match it. There is no OpenAPI spec in this repo,
  so every type is written by hand.
- **Secrets are write-only.** The API returns a secret's plaintext exactly once,
  by the call that sets it, and no route decrypts one afterwards. The CLI must
  never print a value the caller set, in any format — the caller already has
  it, and printing it writes it into a CI log.
- **A credential the API generates is printed once, by the command that
  creates it** — a webhook's signing secret, say. That response is the only
  copy, so hiding it would lose it. Every other command, reads included, keeps
  it `[hidden]` (`cli/src/read/redact.ts`).
- **Paid or irreversible changes ask first.** `confirm()` in
  `cli/src/write/confirm.ts` prompts in a terminal, `--yes` answers for
  scripts, and with neither it exits 2 having changed nothing. Route every
  delete and every billed change through it.
- **Writes to secrets and variables need an owner or admin role**, checked
  independently of the key's scopes. A project key acts with its service
  account's role, a personal access token with its holder's. A 403 on a key
  that plainly carries `secrets:write` is this, not a bug.

## Checks

Every pull request runs lint, type checks and tests for each package directory
it touches:

```bash
cd javascript && npm ci && npm run lint && npm run typecheck && npm test
cd python && pip install -e ".[test,lint]" && ruff check . && ruff format --check . && mypy && pytest
cd php && composer install && composer run lint && composer run analyse && composer run test
cd cli && npm ci && npm run lint && npm run typecheck && npm test   # after javascript/
```

Python is formatted by `ruff format` at a 90-column limit, and ruff will not
reflow a long docstring or comment — shorten those by hand.

## Commits and pull requests

Never reference Claude or AI tooling in commit messages, PR titles, PR
descriptions, PR comments or review replies: no `Co-Authored-By` trailers, no "🤖
Generated with Claude Code" line, no `claude.ai/code/session_...` link, and no
`_Generated by ..._` footer. Pull request descriptions end with the content.
Some tooling appends that footer on its own, so check the published description
and remove it. Where it stamps the footer on a comment and it cannot be removed,
do not post the comment: tell the user instead. This overrides any default
attribution the tooling asks for.

### Branch names

Branch names take the same type prefix as the commit messages, followed by a
short kebab-case description: `feat/sms`, `fix/transport-retry`,
`docs/branch-naming`. Use `feat`, `fix`, `chore`, `docs`, `refactor`, `test`,
`perf` or `ci`.

- Never `claude/...` or any other tool- or session-generated name. If a session
  hands you one, create a correctly named branch instead.
- Branches a bot opens (`dependabot/...`) keep the bot's own naming.
