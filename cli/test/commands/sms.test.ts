import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { run } from "../../src/cli";
import { smsParts, toMinorUnits } from "../../src/commands/sms";
import type * as Stdin from "../../src/stdin";
import { askYesNo, readStdin, stdinIsTty } from "../../src/stdin";

/**
 * Drives `cosmoner sms` through the real entry point against a mocked API.
 * Stdin is mocked rather than fed: the command runs in this process, where the
 * real stdin belongs to the test runner and reading it would hang.
 */

vi.mock("../../src/stdin", async (importOriginal) => ({
  ...(await importOriginal<typeof Stdin>()),
  readStdin: vi.fn(),
  stdinIsTty: vi.fn(),
  askYesNo: vi.fn(),
}));

const API = "https://api.test.dev/v1/projects/proj-1/sms";
const ENV = {
  COSMONER_API_KEY: "key-123",
  COSMONER_PROJECT_ID: "proj-1",
  COSMONER_API_URL: "https://api.test.dev",
};

const ACCOUNT = {
  balance: 10000,
  currency: "SEK",
  autoTopUp: { enabled: false, threshold: null, amount: null, failedAt: null },
  dailyPartLimit: 500,
  dailyPartsUsed: 12,
  dailyWindowResetsAt: null,
  suspended: false,
  pendingTopUp: null,
  prices: [{ country: "SE", name: "Sweden", pricePerPart: 70 }],
  topUpBounds: { min: 10000, max: 1000000, thresholdMax: 1000000 },
  priceCurrency: "SEK",
};

const MESSAGE = {
  id: "sms_1",
  from: "Acme",
  to: "+46701234567",
  country: "SE",
  parts: 1,
  price: 70,
  currency: "SEK",
  status: "SENDING",
  failureReason: null,
  failureCode: null,
  createdAt: "2026-12-01T09:00:00.000Z",
  deliveredAt: null,
};

const SENDER = {
  id: "snd_1",
  name: "Acme",
  status: "APPROVED",
  purpose: "Order confirmations for Acme customers",
  rejectionReason: null,
  createdAt: "2026-12-01T09:00:00.000Z",
  reviewedAt: "2026-12-01T09:00:00.000Z",
  revokedAt: null,
  reviewedAutomatically: true,
  reviewTicketId: null,
};

const TOP_UP = {
  id: "tu_1",
  trigger: "MANUAL",
  status: "PAID",
  amount: 10000,
  currency: "SEK",
  failureReason: null,
  failureCode: null,
  createdAt: "2026-12-01T09:00:00.000Z",
  paidAt: "2026-12-01T09:00:01.000Z",
  paymentUrl: null,
  invoiceUrl: "https://invoices.test/tu_1",
  tax: 2500,
  total: 12500,
};

let out: string[];
let err: string[];
let fetchSpy: ReturnType<typeof vi.spyOn>;
let workspace: string;

/** A JSON response with the API's success envelope. */
function ok(data: unknown, status = 200): Response {
  return new Response(JSON.stringify({ success: true, data }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/** A JSON response with the API's error envelope. */
function fail(status: number, code: string, message: string): Response {
  return new Response(JSON.stringify({ success: false, error: { code, message } }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/** Runs `cosmoner sms` with the given arguments. */
async function sms(...argv: string[]) {
  const code = await run(["sms", ...argv], workspace, false, ENV);
  return { code, stdout: out.join("\n"), stderr: err.join("\n") };
}

/** The method, URL and parsed body of the nth request the spy captured. */
function request(index: number): { method: string; url: string; body: unknown } {
  const [url, init] = fetchSpy.mock.calls[index] as [string, RequestInit];
  return {
    method: init.method ?? "GET",
    url: String(url),
    body: typeof init.body === "string" ? (JSON.parse(init.body) as unknown) : undefined,
  };
}

/** The requests that changed something. */
function writes(): Array<{ method: string; url: string; body: unknown }> {
  return Array.from({ length: fetchSpy.mock.calls.length }, (_, i) => request(i)).filter(
    (sent) => sent.method !== "GET"
  );
}

beforeEach(() => {
  out = [];
  err = [];
  workspace = mkdtempSync(join(tmpdir(), "cosmoner-sms-"));
  vi.spyOn(console, "log").mockImplementation((...args: unknown[]) => {
    out.push(args.map(String).join(" "));
  });
  vi.spyOn(console, "error").mockImplementation((...args: unknown[]) => {
    err.push(args.map(String).join(" "));
  });
  fetchSpy = vi.spyOn(globalThis, "fetch");
  vi.mocked(stdinIsTty).mockReturnValue(true);
  vi.mocked(askYesNo).mockResolvedValue(true);
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.mocked(readStdin).mockReset();
  vi.mocked(stdinIsTty).mockReset();
  vi.mocked(askYesNo).mockReset();
  rmSync(workspace, { recursive: true, force: true });
});

describe("cosmoner sms status", () => {
  it("prints the balance, limits and prices", async () => {
    fetchSpy.mockResolvedValueOnce(ok(ACCOUNT));

    const { code, stdout } = await sms("status");

    expect(code).toBe(0);
    expect(request(0).url).toBe(API);
    expect(stdout).toContain("100.00 SEK");
    expect(stdout).toContain("12 of 500 parts sent");
    expect(stdout).toContain("0.70 SEK per part (Sweden)");
  });

  it("prints the API's object with --format json", async () => {
    fetchSpy.mockResolvedValueOnce(ok(ACCOUNT));

    const { stdout } = await sms("status", "--format", "json");

    expect(JSON.parse(stdout)).toEqual(ACCOUNT);
  });
});

describe("cosmoner sms send", () => {
  it("shows the cost, asks, and sends", async () => {
    fetchSpy.mockResolvedValueOnce(ok(ACCOUNT)).mockResolvedValueOnce(ok({ message: MESSAGE, balance: 9930 }, 201));

    const { code, stdout, stderr } = await sms("send", "+46701234567", "--from", "Acme", "--message", "Your order shipped");

    expect(code).toBe(0);
    expect(stderr).toContain("Send an SMS from Acme to +46701234567");
    expect(stderr).toContain("sent as 1 part");
    expect(stderr).toContain("0.70 SEK to Sweden");
    expect(askYesNo).toHaveBeenCalledWith("Send it?");
    expect(writes()).toEqual([
      {
        method: "POST",
        url: `${API}/messages`,
        body: { from: "Acme", to: "+46701234567", message: "Your order shipped" },
      },
    ]);
    expect(stdout).toContain("✓ Sent sms_1 to +46701234567: 1 part, 0.70 SEK. Balance 99.30 SEK.");
  });

  it("sends nothing when the answer is no", async () => {
    vi.mocked(askYesNo).mockResolvedValue(false);
    fetchSpy.mockResolvedValueOnce(ok(ACCOUNT));

    const { code } = await sms("send", "+46701234567", "--from", "Acme", "--message", "Hi");

    expect(code).toBe(1);
    expect(writes()).toEqual([]);
  });

  it("exits 2 without sending when nobody can be asked", async () => {
    vi.mocked(stdinIsTty).mockReturnValue(false);
    fetchSpy.mockResolvedValueOnce(ok(ACCOUNT));

    const { code, stderr } = await sms("send", "+46701234567", "--from", "Acme", "--message", "Hi");

    expect(code).toBe(2);
    expect(stderr).toContain("Rerun with --yes");
    expect(writes()).toEqual([]);
  });

  it("sends at once with --yes, reading piped text and passing the idempotency key", async () => {
    vi.mocked(stdinIsTty).mockReturnValue(false);
    vi.mocked(readStdin).mockReturnValue("Hello from a pipe\n");
    fetchSpy.mockResolvedValueOnce(ok({ message: MESSAGE, balance: 9930 }, 201));

    const { code } = await sms("send", "+46701234567", "--from", "Acme", "--idempotency-key", "order-42", "--yes", "--format", "json");

    expect(code).toBe(0);
    expect(fetchSpy).toHaveBeenCalledTimes(1);
    expect(request(0).body).toEqual({ from: "Acme", to: "+46701234567", message: "Hello from a pipe" });
    const [, init] = fetchSpy.mock.calls[0] as [string, RequestInit];
    expect((init.headers as Record<string, string>)["Idempotency-Key"]).toBe("order-42");
    expect(JSON.parse(out.join("\n"))).toEqual({ message: MESSAGE, balance: 9930 });
  });

  it("reads the text from a file", async () => {
    writeFileSync(join(workspace, "message.txt"), "From a file\n");
    fetchSpy.mockResolvedValueOnce(ok({ message: MESSAGE, balance: 9930 }, 201));

    await sms("send", "+46701234567", "--from", "Acme", "--from-file", "message.txt", "--yes");

    expect(request(0).body).toMatchObject({ message: "From a file" });
  });

  it("exits 1 with the API's reason when it refuses", async () => {
    fetchSpy.mockResolvedValueOnce(
      fail(402, "SMS_INSUFFICIENT_BALANCE", "Not enough SMS balance — top up to send")
    );

    const { code, stderr } = await sms("send", "+46701234567", "--from", "Acme", "--message", "Hi", "--yes");

    expect(code).toBe(1);
    expect(stderr).toContain("SMS_INSUFFICIENT_BALANCE");
  });

  it.each([
    [["send", "--from", "Acme", "--message", "Hi"], "Name the recipient"],
    [["send", "+46701234567", "--message", "Hi"], "Pass --from"],
    [["send", "+46701234567", "--from", "Acme"], "pipe the text in"],
    [["send", "+46701234567", "--from", "Acme", "--message", "Hi", "--from-file", "x"], "not both"],
    [["send", "+46701234567", "--from", "Acme", "--message", "Hi", "--limit", "5"], "--limit does not apply"],
  ])("exits 2 on %j", async (argv, message) => {
    const { code, stderr } = await sms(...argv);

    expect(code).toBe(2);
    expect(stderr).toContain(message);
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});

describe("cosmoner sms messages", () => {
  it("lists the latest page and points at the next", async () => {
    fetchSpy.mockResolvedValueOnce(ok({ items: [MESSAGE], nextCursor: "sms_0" }));

    const { code, stdout, stderr } = await sms("messages", "--limit", "10");

    expect(code).toBe(0);
    expect(request(0).url).toBe(`${API}/messages?limit=10`);
    expect(stdout).toContain("+46701234567");
    expect(stderr).toContain("cosmoner sms messages --cursor sms_0");
  });

  it("reads one message", async () => {
    fetchSpy.mockResolvedValueOnce(ok(MESSAGE));

    const { stdout } = await sms("messages", "sms_1");

    expect(request(0).url).toBe(`${API}/messages/sms_1`);
    expect(stdout).toContain("status:");
    expect(stdout).toContain("SENDING");
  });
});

describe("cosmoner sms senders", () => {
  it("lists them by default", async () => {
    fetchSpy.mockResolvedValueOnce(ok([SENDER]));

    const { code, stdout } = await sms("senders");

    expect(code).toBe(0);
    expect(stdout).toContain("Acme");
    expect(stdout).toContain("APPROVED");
  });

  it("asks for a name", async () => {
    fetchSpy.mockResolvedValueOnce(ok({ ...SENDER, status: "PENDING", reviewedAt: null }, 201));

    const { code, stdout } = await sms("senders", "create", "Acme", "--purpose", "Order confirmations");

    expect(code).toBe(0);
    expect(request(0)).toMatchObject({
      method: "POST",
      url: `${API}/senders`,
      body: { name: "Acme", purpose: "Order confirmations" },
    });
    expect(stdout).toContain("Asked for Acme");
  });

  it("asks a person to review a name by name", async () => {
    fetchSpy
      .mockResolvedValueOnce(ok([{ ...SENDER, status: "REJECTED" }]))
      .mockResolvedValueOnce(ok({ ...SENDER, status: "REJECTED", reviewTicketId: "tkt_1" }, 201));

    const { code, stdout } = await sms("senders", "review", "acme", "--message", "Acme AB owns this trademark.");

    expect(code).toBe(0);
    expect(request(1)).toMatchObject({
      method: "POST",
      url: `${API}/senders/snd_1/review-request`,
      body: { message: "Acme AB owns this trademark." },
    });
    expect(stdout).toContain("tkt_1");
  });

  it("deletes a name after asking", async () => {
    fetchSpy.mockResolvedValueOnce(ok([SENDER])).mockResolvedValueOnce(ok(null));

    const { code } = await sms("senders", "delete", "Acme");

    expect(code).toBe(0);
    expect(askYesNo).toHaveBeenCalledWith("Delete Acme?");
    expect(writes()).toEqual([{ method: "DELETE", url: `${API}/senders/snd_1`, body: undefined }]);
  });

  it("exits 1 for a name the project does not have", async () => {
    fetchSpy.mockResolvedValueOnce(ok([SENDER]));

    const { code, stderr } = await sms("senders", "delete", "Other");

    expect(code).toBe(1);
    expect(stderr).toContain('No sender name "Other"');
    expect(writes()).toEqual([]);
  });

  it("exits 2 on an unknown verb", async () => {
    expect((await sms("senders", "rename", "Acme")).code).toBe(2);
  });
});

describe("cosmoner sms top-up", () => {
  it("shows the charge, asks, and buys in minor units", async () => {
    fetchSpy
      .mockResolvedValueOnce(ok(ACCOUNT))
      .mockResolvedValueOnce(ok({ amount: 10050, tax: 2513, total: 12563, creditApplied: 0, charged: 12563, currency: "SEK" }))
      .mockResolvedValueOnce(ok({ ...TOP_UP, amount: 10050 }, 201));

    const { code, stdout, stderr } = await sms("top-up", "100.50");

    expect(code).toBe(0);
    expect(request(1).url).toBe(`${API}/top-ups/preview?amount=10050`);
    expect(stderr).toContain("The card is charged 125.63 SEK");
    expect(askYesNo).toHaveBeenCalledWith("Buy it?");
    expect(writes()).toEqual([{ method: "POST", url: `${API}/top-ups`, body: { amount: 10050 } }]);
    expect(stdout).toContain("✓ Bought 100.50 SEK of SMS credit.");
  });

  it("still asks when the key cannot preview the charge", async () => {
    fetchSpy
      .mockResolvedValueOnce(ok(ACCOUNT))
      .mockResolvedValueOnce(fail(403, "INSUFFICIENT_SCOPE", "Needs billing:read"))
      .mockResolvedValueOnce(ok(TOP_UP, 201));

    const { code, stderr } = await sms("top-up", "100");

    expect(code).toBe(0);
    expect(stderr).toContain("Tax, where it applies, is added on the invoice.");
  });

  it("points at the payment page when the card asks for confirmation", async () => {
    fetchSpy
      .mockResolvedValueOnce(ok(ACCOUNT))
      .mockResolvedValueOnce(ok({ ...TOP_UP, status: "PENDING", paymentUrl: "https://pay.test/tu_1" }, 202));

    const { code, stdout } = await sms("top-up", "100", "--yes");

    expect(code).toBe(0);
    expect(stdout).toContain("Confirm it at https://pay.test/tu_1");
  });

  it("exits 2 on an amount the currency cannot hold, before buying", async () => {
    fetchSpy.mockResolvedValueOnce(ok(ACCOUNT));

    const { code, stderr } = await sms("top-up", "10.505", "--yes");

    expect(code).toBe(2);
    expect(stderr).toContain("must be an amount in SEK");
    expect(writes()).toEqual([]);
  });
});

describe("cosmoner sms auto-top-up", () => {
  it("turns it on after asking", async () => {
    fetchSpy
      .mockResolvedValueOnce(ok(ACCOUNT))
      .mockResolvedValueOnce(ok({ ...ACCOUNT, autoTopUp: { enabled: true, threshold: 2000, amount: 10000, failedAt: null } }));

    const { code, stdout } = await sms("auto-top-up", "on", "--threshold", "20", "--amount", "100");

    expect(code).toBe(0);
    expect(askYesNo).toHaveBeenCalledWith("Turn it on?");
    expect(writes()).toEqual([
      { method: "PUT", url: `${API}/auto-top-up`, body: { enabled: true, threshold: 2000, amount: 10000 } },
    ]);
    expect(stdout).toContain("Auto top-up is on: 100.00 SEK below 20.00 SEK");
  });

  it("turns it off without asking", async () => {
    fetchSpy.mockResolvedValueOnce(ok(ACCOUNT));

    const { code } = await sms("auto-top-up", "off");

    expect(code).toBe(0);
    expect(askYesNo).not.toHaveBeenCalled();
    expect(writes()).toEqual([{ method: "PUT", url: `${API}/auto-top-up`, body: { enabled: false } }]);
  });

  it("exits 2 when the amount does not exceed the threshold", async () => {
    fetchSpy.mockResolvedValueOnce(ok(ACCOUNT));

    const { code } = await sms("auto-top-up", "on", "--threshold", "100", "--amount", "100", "--yes");

    expect(code).toBe(2);
    expect(writes()).toEqual([]);
  });

  it.each([
    [["auto-top-up"], "Pass on or off"],
    [["auto-top-up", "on", "--amount", "100"], "needs --threshold and --amount"],
    [["auto-top-up", "off", "--amount", "100"], "do not apply"],
  ])("exits 2 on %j", async (argv, message) => {
    const { code, stderr } = await sms(...argv);

    expect(code).toBe(2);
    expect(stderr).toContain(message);
  });
});

describe("usage", () => {
  it("exits 2 with no subcommand or an unknown one", async () => {
    expect((await sms()).code).toBe(2);
    expect((await sms("constructor")).code).toBe(2);
    expect((await sms("blast")).code).toBe(2);
  });
});

describe("toMinorUnits", () => {
  it("converts an amount in the currency", () => {
    expect(toMinorUnits("100", "SEK", "x")).toBe(10000);
    expect(toMinorUnits("99.5", "SEK", "x")).toBe(9950);
    expect(toMinorUnits("0", "SEK", "x")).toBe(0);
    expect(toMinorUnits("500", "JPY", "x")).toBe(500);
  });

  it.each(["1.234", "-5", "1e3", "", "abc"])("refuses %j", (raw) => {
    expect(() => toMinorUnits(raw, "SEK", "--amount")).toThrow("--amount must be an amount in SEK");
  });
});

describe("smsParts", () => {
  it("counts GSM-7 and UCS-2 parts the way the network bills them", () => {
    expect(smsParts("a".repeat(160))).toEqual({ parts: 1, encoding: "GSM-7" });
    expect(smsParts("a".repeat(161))).toEqual({ parts: 2, encoding: "GSM-7" });
    expect(smsParts("€".repeat(80))).toEqual({ parts: 1, encoding: "GSM-7" });
    expect(smsParts(`${"a".repeat(69)}😀`)).toEqual({ parts: 2, encoding: "UCS-2" });
    expect(smsParts("a".repeat(70).replace("a", "ł"))).toEqual({ parts: 1, encoding: "UCS-2" });
  });
});
