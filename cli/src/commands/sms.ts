/**
 * `cosmoner sms` — send text messages from a project's prepaid balance, manage
 * the sender names they go out under, and buy the credit that pays for them.
 *
 * Its own command rather than a product in read/products.ts: SMS is an account
 * with a balance, a message log and a set of names, not a list of resources
 * each with a name to pick out.
 *
 * Every change that spends money asks first, through confirm(): a send spends
 * the balance, a top-up and auto top-up charge the card. Amounts on the
 * command line are in the project's billing currency (`100` or `99.50`),
 * converted here to the minor units the API takes.
 */

import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import type { Cosmoner, SmsAccount, SmsMessage, SmsSender, SmsTopUp, SmsTopUpPreview } from "@cosmoner/sdk";

import { readChoice, readValue, rejectUnknownFlags, UsageError, type ParsedArgs } from "../args";
import { makeClient } from "../credentials";
import { readStdin, stdinIsTty } from "../stdin";
import { confirm, refusal } from "../write/confirm";
import { day, explain, renderTable } from "./config-entries";
import { formatAmount, fractionDigits, readLimit } from "./invoices";

export const SMS_HELP = `cosmoner sms <command> [options]

Sends text messages from a project's prepaid SMS balance, under a sender name
the project has had approved, and buys the credit that pays for them.

  cosmoner sms status                         Balance, auto top-up, daily
                                              limit and prices.
  cosmoner sms send <to> --from <sender>      Send one message. Asks first.
  cosmoner sms messages [<id>]                The latest messages, or one.
  cosmoner sms senders get [<name>]           Sender names and their review.
  cosmoner sms senders create <name> --purpose <text>
  cosmoner sms senders review <name> --message <text>
  cosmoner sms senders delete <name>          Asks first.
  cosmoner sms top-ups                        The latest top-ups.
  cosmoner sms top-up <amount>                Buy credit. Asks first.
  cosmoner sms auto-top-up on --threshold <amount> --amount <amount>
  cosmoner sms auto-top-up off

send takes the recipient in international format, such as +46701234567, and
the text from --message, --from-file, or whatever is piped in, in that order.
A longer text is sent as several parts, up to six, each charged.

Amounts are in the project's billing currency: 100 or 99.50.

Options
  --from <sender>          send: an approved sender name of the project.
  --message <text>         send: the text. senders review: why the project
                           may use the name.
  --from-file <path>       send: read the text from a file.
  --idempotency-key <key>  send: repeating a key returns the message it
                           already sent instead of sending and charging again.
  --purpose <text>         senders create: who the name stands for and what
                           will be sent, for the review.
  --threshold <amount>     auto-top-up on: top up when a send leaves the
                           balance below this.
  --amount <amount>        auto-top-up on: how much to buy each time.
  --limit <n>              messages, top-ups: how many, 1 to 100. Default 25.
  --cursor <cursor>        messages, top-ups: the next page, as the last one
                           printed it.
  --yes                    Answer the confirmation in advance, for scripts.
  --format <format>        text (default) or json.
  --project <project>      Project to work in, by slug or id. Defaults to
                           COSMONER_PROJECT_ID, then the one set with cosmoner use.

Environment
  COSMONER_API_KEY     API key to use instead of cosmoner login. Every command
                       needs sms:read; send and senders changes sms:write;
                       top-up and auto-top-up billing:write.
  COSMONER_PROJECT_ID  Project to use when --project is not given.
  COSMONER_API_URL     API base URL. Defaults to https://api.cosmoner.com.

Exit code is 0 on success, 1 when the API refused or the confirmation was
declined, and 2 when the command itself was wrong or a confirmation is needed
and there is no terminal to ask in.`;

/** Flags taking a separate value. */
export const SMS_VALUE_FLAGS = [
  "from",
  "message",
  "from-file",
  "idempotency-key",
  "purpose",
  "threshold",
  "amount",
  "limit",
  "cursor",
  "format",
  "project",
];

const FORMATS = ["text", "json"] as const;
type Format = (typeof FORMATS)[number];

/** The flags each command takes, beyond --format and --project, which they all take. */
const COMMAND_FLAGS: Record<string, readonly string[]> = {
  status: [],
  send: ["from", "message", "from-file", "idempotency-key", "yes"],
  messages: ["limit", "cursor"],
  "senders get": [],
  "senders create": ["purpose"],
  "senders review": ["message"],
  "senders delete": ["yes"],
  "top-ups": ["limit", "cursor"],
  "top-up": ["yes"],
  "auto-top-up": ["threshold", "amount", "yes"],
};

const SENDER_VERBS = ["get", "create", "review", "delete"] as const;

/** Runs `cosmoner sms`, returning the exit code. */
export async function runSms(args: ParsedArgs, cwd: string, env: NodeJS.ProcessEnv): Promise<number> {
  rejectUnknownFlags(args, [...SMS_VALUE_FLAGS, "yes", "help"]);

  const [command, ...rest] = args.positional;
  if (command === undefined) throw new UsageError("Name what to do: cosmoner sms status");

  let key = command;
  let operands = rest;
  if (command === "senders") {
    const verb = rest[0] ?? "get";
    if (!(SENDER_VERBS as readonly string[]).includes(verb)) {
      throw new UsageError(`Unknown subcommand "cosmoner sms senders ${verb}"`);
    }
    key = `senders ${verb}`;
    operands = rest.slice(1);
  }
  if (!Object.hasOwn(COMMAND_FLAGS, key)) throw new UsageError(`Unknown subcommand "cosmoner sms ${command}"`);
  const allowed = COMMAND_FLAGS[key];
  for (const name of args.flags.keys()) {
    if (name !== "help" && name !== "format" && name !== "project" && !allowed.includes(name)) {
      throw new UsageError(`--${name} does not apply to cosmoner sms ${key}`);
    }
  }

  const format = readChoice<Format>(args, "format", FORMATS, "text");
  const plan = readPlan(key, operands, args, cwd);
  const client = await makeClient(args, env, scopeFor(key));

  try {
    switch (plan.kind) {
      case "status":
        return await status(client, format);
      case "send":
        return await send(client, args, plan, format);
      case "messages":
        return await messages(client, plan.id, plan.limit, plan.cursor, format);
      case "senders get":
        return await senders(client, plan.name, format);
      case "senders create":
        return await createSender(client, plan.name, plan.purpose, format);
      case "senders review":
        return await reviewSender(client, plan.name, plan.message, format);
      case "senders delete":
        return await deleteSender(client, args, plan.name, format);
      case "top-ups":
        return await topUps(client, plan.limit, plan.cursor, format);
      case "top-up":
        return await topUp(client, args, plan.amount, format);
      case "auto-top-up":
        return await autoTopUp(client, args, plan, format);
    }
  } catch (err) {
    // An amount is checked against the project's currency, which takes a
    // request to learn; a bad one is still the command line's fault.
    if (err instanceof UsageError) throw err;
    console.error(explain(err));
    return 1;
  }
}

/** What one command line asks for, checked in full before any request is sent. */
type Plan =
  | { kind: "status" }
  | { kind: "send"; to: string; from: string; message: string; idempotencyKey: string | undefined }
  | { kind: "messages"; id: string | undefined; limit: number; cursor: string | undefined }
  | { kind: "senders get"; name: string | undefined }
  | { kind: "senders create"; name: string; purpose: string }
  | { kind: "senders review"; name: string; message: string }
  | { kind: "senders delete"; name: string }
  | { kind: "top-ups"; limit: number; cursor: string | undefined }
  | { kind: "top-up"; amount: string }
  | { kind: "auto-top-up"; enabled: boolean; threshold: string | undefined; amount: string | undefined };

/** Reads the operands and flags of one command, refusing what does not fit it. */
function readPlan(key: string, operands: string[], args: ParsedArgs, cwd: string): Plan {
  const [first, ...extra] = operands;
  if (extra.length > 0) throw new UsageError(`Unexpected argument "${extra[0]}"`);

  switch (key) {
    case "status":
      if (first !== undefined) throw new UsageError(`Unexpected argument "${first}"`);
      return { kind: "status" };
    case "send": {
      if (first === undefined) throw new UsageError("Name the recipient: cosmoner sms send +46701234567 --from <sender>");
      const from = readValue(args, "from");
      if (!from) throw new UsageError("Pass --from with an approved sender name");
      return { kind: "send", to: first, from, message: readText(args, cwd), idempotencyKey: readValue(args, "idempotency-key") };
    }
    case "messages":
      if (first !== undefined && (readValue(args, "limit") !== undefined || readValue(args, "cursor") !== undefined)) {
        throw new UsageError("--limit and --cursor list messages; drop them to read one");
      }
      return { kind: "messages", id: first, limit: readLimit(args), cursor: readValue(args, "cursor") };
    case "top-ups":
      if (first !== undefined) throw new UsageError(`Unexpected argument "${first}"`);
      return { kind: "top-ups", limit: readLimit(args), cursor: readValue(args, "cursor") };
    case "senders get":
      return { kind: "senders get", name: first };
    case "senders create": {
      if (first === undefined) throw new UsageError("Name the sender: cosmoner sms senders create <name> --purpose <text>");
      const purpose = readValue(args, "purpose");
      if (!purpose) throw new UsageError("Pass --purpose: who the name stands for and what will be sent");
      return { kind: "senders create", name: first, purpose };
    }
    case "senders review": {
      if (first === undefined) throw new UsageError("Name the sender: cosmoner sms senders review <name> --message <text>");
      const message = readValue(args, "message");
      if (!message) throw new UsageError("Pass --message: whose the name is and how the project is connected to it");
      return { kind: "senders review", name: first, message };
    }
    case "senders delete":
      if (first === undefined) throw new UsageError("Name the sender: cosmoner sms senders delete <name>");
      return { kind: "senders delete", name: first };
    case "top-up":
      if (first === undefined) throw new UsageError("Name the amount: cosmoner sms top-up 100");
      return { kind: "top-up", amount: first };
    default: {
      // auto-top-up
      if (first !== "on" && first !== "off") throw new UsageError("Pass on or off: cosmoner sms auto-top-up on|off");
      const threshold = readValue(args, "threshold");
      const amount = readValue(args, "amount");
      if (first === "off") {
        if (threshold !== undefined || amount !== undefined) {
          throw new UsageError("--threshold and --amount do not apply to auto-top-up off");
        }
        return { kind: "auto-top-up", enabled: false, threshold: undefined, amount: undefined };
      }
      if (threshold === undefined || amount === undefined) {
        throw new UsageError("auto-top-up on needs --threshold and --amount");
      }
      return { kind: "auto-top-up", enabled: true, threshold, amount };
    }
  }
}

/** The scope a command needs, named in the message when no credential is found. */
function scopeFor(key: string): string {
  if (key === "top-up" || key === "auto-top-up") return "billing:write";
  if (key === "send" || key === "senders create" || key === "senders review" || key === "senders delete") {
    return "sms:write";
  }
  return "sms:read";
}

/**
 * The text to send, from --message, --from-file, or a pipe, in that order. A
 * single trailing newline from a file or a pipe is dropped, as `echo` and most
 * editors add one.
 */
function readText(args: ParsedArgs, cwd: string): string {
  const inline = readValue(args, "message");
  const file = readValue(args, "from-file");
  if (inline !== undefined && file !== undefined) throw new UsageError("Pass --message or --from-file, not both");
  if (inline !== undefined) {
    if (!inline) throw new UsageError("--message is empty");
    return inline;
  }

  let text: string;
  if (file !== undefined) {
    try {
      text = readFileSync(resolve(cwd, file), "utf8");
    } catch {
      throw new UsageError(`Cannot read ${file}`);
    }
  } else {
    if (stdinIsTty()) throw new UsageError("Pass --message or --from-file, or pipe the text in");
    text = readStdin();
  }
  const trimmed = text.replace(/\r?\n$/, "");
  if (!trimmed) throw new UsageError(file !== undefined ? `${file} is empty` : "Nothing was piped in");
  return trimmed;
}

/**
 * An amount in the billing currency as the minor units the API takes:
 * `99.50` SEK is 9950. More decimals than the currency has is a usage error,
 * never a rounding.
 */
export function toMinorUnits(raw: string, currency: string, flag: string): number {
  const digits = fractionDigits(currency);
  const match = /^(\d+)(?:\.(\d+))?$/.exec(raw);
  if (!match || (match[2] ?? "").length > digits) {
    const example = digits > 0 ? ` such as 100 or 99.${"5".padEnd(digits, "0")}` : " such as 100";
    throw new UsageError(`${flag} must be an amount in ${currency},${example}`);
  }
  const fraction = (match[2] ?? "").padEnd(digits, "0");
  return Number(match[1]) * 10 ** digits + Number(fraction || "0");
}

/** The currency the project pays in, or would on its first top-up. */
function currencyOf(account: SmsAccount): string {
  return account.currency ?? account.priceCurrency;
}

/** `status`: the account at a glance. */
async function status(client: Cosmoner, format: Format): Promise<number> {
  const { data } = await client.sms.account();
  if (format === "json") {
    console.log(JSON.stringify(data, null, 2));
    return 0;
  }
  printFields(accountFields(data));
  return 0;
}

/** The account as label/value pairs. */
function accountFields(account: SmsAccount): Array<[string, string]> {
  const currency = currencyOf(account);
  const auto = account.autoTopUp;
  const autoLine = auto.enabled
    ? `buys ${formatAmount(auto.amount ?? 0, currency)} below ${formatAmount(auto.threshold ?? 0, currency)}` +
      (auto.failedAt ? ` (paused: the payment failed ${day(auto.failedAt)})` : "")
    : "off";
  const fields: Array<[string, string]> = [
    ["balance", formatAmount(account.balance, currency)],
    ["auto top-up", autoLine],
    ["today", `${account.dailyPartsUsed} of ${account.dailyPartLimit} parts sent`],
    ["suspended", account.suspended ? "yes — contact support" : "no"],
  ];
  if (account.pendingTopUp) {
    const pending = account.pendingTopUp;
    fields.push(["pending top-up", `${formatAmount(pending.amount, pending.currency)}${pending.paymentUrl ? `, pay at ${pending.paymentUrl}` : ""}`]);
  }
  for (const price of account.prices) {
    fields.push([`price ${price.country}`, `${formatAmount(price.pricePerPart, account.priceCurrency)} per part (${price.name})`]);
  }
  return fields;
}

/** `send`: shows what the message will cost, asks, then sends it. */
async function send(
  client: Cosmoner,
  args: ParsedArgs,
  plan: Extract<Plan, { kind: "send" }>,
  format: Format
): Promise<number> {
  if (args.flags.get("yes") !== true) {
    const { data: account } = await client.sms.account();
    const { parts, encoding } = smsParts(plan.message);
    const prices = account.prices
      .map((price) => `${formatAmount(price.pricePerPart, account.priceCurrency)} to ${price.name}`)
      .join(", ");
    const summary = [
      `Send an SMS from ${plan.from} to ${plan.to}:`,
      `  ${plan.message.length} characters (${encoding}), sent as ${parts} part${parts === 1 ? "" : "s"}, each charged.`,
      `  A part costs ${prices || "the destination's price"}. Balance: ${formatAmount(account.balance, currencyOf(account))}.`,
    ].join("\n");
    const stop = refusal(await confirm(args, summary, "Send it?"));
    if (stop !== null) return stop;
  }

  const { data } = await client.sms.send({
    from: plan.from,
    to: plan.to,
    message: plan.message,
    idempotencyKey: plan.idempotencyKey,
  });
  if (format === "json") {
    console.log(JSON.stringify(data, null, 2));
    return 0;
  }
  const { message } = data;
  console.log(
    `✓ Sent ${message.id} to ${message.to}: ${message.parts} part${message.parts === 1 ? "" : "s"}, ` +
      `${formatAmount(message.price, message.currency)}. Balance ${formatAmount(data.balance, message.currency)}.`
  );
  return 0;
}

/** `messages`: the latest page, or one message. */
async function messages(
  client: Cosmoner,
  id: string | undefined,
  limit: number,
  cursor: string | undefined,
  format: Format
): Promise<number> {
  if (id !== undefined) {
    const { data } = await client.sms.getMessage(id);
    if (format === "json") console.log(JSON.stringify(data, null, 2));
    else printFields(messageFields(data));
    return 0;
  }

  const { data: page } = await client.sms.listMessages({ limit, cursor });
  if (format === "json") {
    console.log(JSON.stringify(page.items, null, 2));
  } else if (page.items.length === 0) {
    console.log("No messages.");
  } else {
    console.log(
      renderTable(
        ["DATE", "TO", "FROM", "PARTS", "PRICE", "STATUS", "ID"],
        page.items.map((message) => [
          day(message.createdAt),
          message.to,
          message.from,
          String(message.parts),
          formatAmount(message.price, message.currency),
          message.status,
          message.id,
        ])
      )
    );
  }
  nextPage(page.nextCursor, "messages");
  return 0;
}

/** One message as label/value pairs. */
function messageFields(message: SmsMessage): Array<[string, string]> {
  return [
    ["id", message.id],
    ["status", message.status],
    ["from", message.from],
    ["to", `${message.to} (${message.country})`],
    ["parts", String(message.parts)],
    ["price", formatAmount(message.price, message.currency)],
    ["sent", message.createdAt],
    ["delivered", message.deliveredAt ?? "-"],
    ...(message.failureReason ? ([["failure", message.failureReason]] as Array<[string, string]>) : []),
  ];
}

/** `senders get`: every name, or one. */
async function senders(client: Cosmoner, name: string | undefined, format: Format): Promise<number> {
  if (name !== undefined) {
    const sender = await findSender(client, name);
    if (!sender) return 1;
    if (format === "json") console.log(JSON.stringify(sender, null, 2));
    else printFields(senderFields(sender));
    return 0;
  }

  const { data } = await client.sms.listSenders();
  if (format === "json") {
    console.log(JSON.stringify(data, null, 2));
  } else if (data.length === 0) {
    console.log("No sender names. Ask for one with cosmoner sms senders create <name> --purpose <text>.");
  } else {
    console.log(
      renderTable(
        ["NAME", "STATUS", "ASKED", "ID"],
        data.map((sender) => [sender.name, sender.status, day(sender.createdAt), sender.id])
      )
    );
  }
  return 0;
}

/** One sender as label/value pairs. */
function senderFields(sender: SmsSender): Array<[string, string]> {
  const fields: Array<[string, string]> = [
    ["name", sender.name],
    ["status", sender.status],
    ["id", sender.id],
    ["purpose", sender.purpose],
    ["asked", day(sender.createdAt)],
    ["reviewed", sender.reviewedAt ? `${day(sender.reviewedAt)}${sender.reviewedAutomatically ? " (automatically)" : ""}` : "-"],
  ];
  if (sender.rejectionReason) fields.push(["reason", sender.rejectionReason]);
  if (sender.revokedAt) fields.push(["revoked", day(sender.revokedAt)]);
  if (sender.reviewTicketId) fields.push(["review ticket", sender.reviewTicketId]);
  return fields;
}

/** `senders create`: asks for a name, which may be decided at once. */
async function createSender(client: Cosmoner, name: string, purpose: string, format: Format): Promise<number> {
  const { data } = await client.sms.createSender({ name, purpose });
  if (format === "json") {
    console.log(JSON.stringify(data, null, 2));
    return 0;
  }
  if (data.status === "APPROVED") {
    console.log(`✓ ${data.name} is approved and can send now.`);
  } else if (data.status === "REJECTED") {
    console.log(`${data.name} was rejected: ${data.rejectionReason ?? "no reason given"}`);
    if (data.reviewedAutomatically) {
      console.log(`Ask a person to look again with cosmoner sms senders review ${data.name} --message <text>.`);
    }
  } else {
    console.log(`✓ Asked for ${data.name}. It can send once it is approved; cosmoner sms senders get ${data.name} shows where it is.`);
  }
  return 0;
}

/** `senders review`: asks a person to look again at an automatic rejection. */
async function reviewSender(client: Cosmoner, name: string, message: string, format: Format): Promise<number> {
  const sender = await findSender(client, name);
  if (!sender) return 1;
  const { data } = await client.sms.requestSenderReview(sender.id, { message });
  if (format === "json") console.log(JSON.stringify(data, null, 2));
  else console.log(`✓ Asked for a review of ${data.name}. Support ticket ${data.reviewTicketId ?? "-"}.`);
  return 0;
}

/** `senders delete`: removes a pending or approved name, after asking. */
async function deleteSender(client: Cosmoner, args: ParsedArgs, name: string, format: Format): Promise<number> {
  const sender = await findSender(client, name);
  if (!sender) return 1;
  const stop = refusal(
    await confirm(args, `Delete the sender name ${sender.name}. Nothing more can be sent under it.`, `Delete ${sender.name}?`)
  );
  if (stop !== null) return stop;

  await client.sms.deleteSender(sender.id);
  if (format === "json") console.log(JSON.stringify({ deleted: sender.name, id: sender.id }, null, 2));
  else console.log(`✓ Deleted ${sender.name}`);
  return 0;
}

/** Finds a sender by name (case-insensitively, as the network shows it) or by id. */
async function findSender(client: Cosmoner, ref: string): Promise<SmsSender | undefined> {
  const { data } = await client.sms.listSenders();
  const match =
    data.find((sender) => sender.id === ref) ?? data.find((sender) => sender.name.toLowerCase() === ref.toLowerCase());
  if (!match) console.error(`No sender name "${ref}" in this project.`);
  return match;
}

/** `top-ups`: the latest page of top-ups. */
async function topUps(client: Cosmoner, limit: number, cursor: string | undefined, format: Format): Promise<number> {
  const { data: page } = await client.sms.listTopUps({ limit, cursor });
  if (format === "json") {
    console.log(JSON.stringify(page.items, null, 2));
  } else if (page.items.length === 0) {
    console.log("No top-ups.");
  } else {
    console.log(
      renderTable(
        ["DATE", "STATUS", "TRIGGER", "AMOUNT", "ID"],
        page.items.map((item) => [
          day(item.createdAt),
          item.status,
          item.trigger,
          formatAmount(item.amount, item.currency),
          item.id,
        ])
      )
    );
  }
  nextPage(page.nextCursor, "top-ups");
  return 0;
}

/** `top-up`: shows what the card will be charged, asks, then buys. */
async function topUp(client: Cosmoner, args: ParsedArgs, raw: string, format: Format): Promise<number> {
  const { data: account } = await client.sms.account();
  const currency = currencyOf(account);
  const amount = toMinorUnits(raw, currency, "The amount");

  if (args.flags.get("yes") !== true) {
    const preview = await tryPreview(client, amount);
    const stop = refusal(await confirm(args, topUpSummary(amount, currency, preview), "Buy it?"));
    if (stop !== null) return stop;
  }

  // Not retried by the SDK on a timeout or 5xx: the card may have been charged.
  const { data } = await client.sms.createTopUp({ amount });
  if (format === "json") {
    console.log(JSON.stringify(data, null, 2));
    return data.status === "FAILED" || data.status === "VOID" ? 1 : 0;
  }
  return reportTopUp(data);
}

/**
 * Prices a top-up, or null when it cannot be priced: previewing needs
 * billing:read, which a key that may buy does not necessarily carry.
 */
async function tryPreview(client: Cosmoner, amount: number): Promise<SmsTopUpPreview | null> {
  try {
    return (await client.sms.previewTopUp({ amount })).data;
  } catch {
    return null;
  }
}

/** What a top-up will charge, for the confirmation. */
function topUpSummary(amount: number, currency: string, preview: SmsTopUpPreview | null): string {
  const lines = [`Buy ${formatAmount(amount, currency)} of SMS credit, charged to the project's card.`];
  if (preview !== null && preview.charged !== null && preview.tax !== null) {
    lines.push(
      `  Tax ${formatAmount(preview.tax, preview.currency)}, total ${formatAmount(preview.total ?? 0, preview.currency)}.`
    );
    if (preview.creditApplied > 0) {
      lines.push(`  Account credit covers ${formatAmount(preview.creditApplied, preview.currency)}.`);
    }
    lines.push(`  The card is charged ${formatAmount(preview.charged, preview.currency)}.`);
  } else {
    lines.push("  Tax, where it applies, is added on the invoice.");
  }
  return lines.join("\n");
}

/** How a top-up came out, and its exit code. */
function reportTopUp(result: SmsTopUp): number {
  const amount = formatAmount(result.amount, result.currency);
  switch (result.status) {
    case "PAID":
      console.log(`✓ Bought ${amount} of SMS credit.${result.invoiceUrl ? ` Invoice: ${result.invoiceUrl}` : ""}`);
      return 0;
    case "PENDING":
      console.log(
        `The top-up of ${amount} is waiting for payment.${result.paymentUrl ? ` Confirm it at ${result.paymentUrl}` : ""}`
      );
      return 0;
    default:
      console.error(`The top-up of ${amount} failed: ${result.failureReason ?? result.status}`);
      return 1;
  }
}

/** `auto-top-up on|off`. Turning it on lets later sends charge the card, so it asks. */
async function autoTopUp(
  client: Cosmoner,
  args: ParsedArgs,
  plan: Extract<Plan, { kind: "auto-top-up" }>,
  format: Format
): Promise<number> {
  let params: { enabled: boolean; threshold?: number; amount?: number } = { enabled: false };
  if (plan.enabled) {
    const { data: account } = await client.sms.account();
    const currency = currencyOf(account);
    const threshold = toMinorUnits(plan.threshold as string, currency, "--threshold");
    const amount = toMinorUnits(plan.amount as string, currency, "--amount");
    if (amount <= threshold) throw new UsageError("--amount must be more than --threshold");
    params = { enabled: true, threshold, amount };

    const summary =
      `Turn on auto top-up: whenever a send leaves the balance below ${formatAmount(threshold, currency)}, ` +
      `buy ${formatAmount(amount, currency)} of credit, charged to the project's card.`;
    const stop = refusal(await confirm(args, summary, "Turn it on?"));
    if (stop !== null) return stop;
  }

  const { data } = await client.sms.setAutoTopUp(params);
  if (format === "json") {
    console.log(JSON.stringify(data, null, 2));
    return 0;
  }
  const currency = currencyOf(data);
  console.log(
    data.autoTopUp.enabled
      ? `✓ Auto top-up is on: ${formatAmount(data.autoTopUp.amount ?? 0, currency)} below ${formatAmount(data.autoTopUp.threshold ?? 0, currency)}.`
      : "✓ Auto top-up is off."
  );
  return 0;
}

/** Points at the next page, on stderr so a script reading JSON is not handed a sentence. */
function nextPage(cursor: string | null, command: string): void {
  if (cursor) console.error(`More: cosmoner sms ${command} --cursor ${cursor}`);
}

/** Prints label/value pairs in an aligned column. */
function printFields(fields: Array<[string, string]>): void {
  const width = Math.max(...fields.map(([key]) => key.length));
  console.log(fields.map(([key, value]) => `${`${key}:`.padEnd(width + 2)}${value}`).join("\n"));
}

/** The GSM 03.38 basic character set; every character outside it forces UCS-2. */
const GSM7_BASIC = new Set(
  "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
);
/** The GSM 03.38 extension table: each costs two characters, an escape and itself. */
const GSM7_EXTENSION = new Set("^{}\\[~]|€\f");

/**
 * How many parts a text is billed as, for the confirmation only — the API
 * counts again and charges what it counts. A part carries 160 GSM-7 or 70
 * UCS-2 characters alone, 153 or 67 once joined to others; one character
 * outside GSM-7 makes the whole text UCS-2.
 */
export function smsParts(text: string): { parts: number; encoding: "GSM-7" | "UCS-2" } {
  let septets = 0;
  for (const char of text) {
    if (GSM7_BASIC.has(char)) septets += 1;
    else if (GSM7_EXTENSION.has(char)) septets += 2;
    else {
      const units = text.length;
      return { parts: units <= 70 ? 1 : Math.ceil(units / 67), encoding: "UCS-2" };
    }
  }
  return { parts: septets <= 160 ? 1 : Math.ceil(septets / 153), encoding: "GSM-7" };
}
