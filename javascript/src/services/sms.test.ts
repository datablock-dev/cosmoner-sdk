import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

import { Cosmoner } from "../index";

const API = "https://api.test.dev";
const P = `${API}/v1/projects/proj-1/sms`;

/** A JSON response with the API's success envelope. */
function ok(data: unknown, status = 200) {
  return new Response(JSON.stringify({ success: true, data }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/** A JSON error response in the API's error envelope. */
function fail(status: number, code: string) {
  return new Response(JSON.stringify({ success: false, error: { code, message: code } }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/** The URL, method, headers and parsed body of the nth request the spy captured. */
function sent(fetchSpy: ReturnType<typeof vi.spyOn>, index = 0) {
  const [url, init] = fetchSpy.mock.calls[index] as [string, RequestInit];
  const body = typeof init.body === "string" ? (JSON.parse(init.body) as unknown) : undefined;
  return { url, method: init.method ?? "GET", headers: init.headers as Record<string, string>, body };
}

const message = {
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

const sender = {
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

describe("SmsService", () => {
  let client: Cosmoner;
  let fetchSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    client = new Cosmoner({ apiKey: "key-123", projectId: "proj-1", baseUrl: API, maxRetries: 0 });
    fetchSpy = vi.spyOn(globalThis, "fetch");
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  describe("send", () => {
    it("posts the message and returns the envelope", async () => {
      fetchSpy.mockResolvedValueOnce(ok({ message, balance: 9930 }, 201));

      const result = await client.sms.send({ from: "Acme", to: "+46701234567", message: "Your order shipped" });

      const request = sent(fetchSpy);
      expect(request.url).toBe(`${P}/messages`);
      expect(request.method).toBe("POST");
      expect(request.body).toEqual({ from: "Acme", to: "+46701234567", message: "Your order shipped" });
      expect(request.headers["Idempotency-Key"]).toEqual(expect.any(String));
      expect(result).toEqual({ success: true, data: { message, balance: 9930 } });
    });

    it("sends the caller's idempotency key", async () => {
      fetchSpy.mockResolvedValueOnce(ok({ message, balance: 9930 }));

      await client.sms.send({ from: "Acme", to: "+46701234567", message: "Hi", idempotencyKey: "order-42" });

      expect(sent(fetchSpy).headers["Idempotency-Key"]).toBe("order-42");
    });

    it("retries a 5xx with the same idempotency key, since the API collapses repeats", async () => {
      const retrying = new Cosmoner({ apiKey: "key-123", projectId: "proj-1", baseUrl: API, maxRetries: 1 });
      vi.spyOn(Math, "random").mockReturnValue(0);
      fetchSpy.mockResolvedValueOnce(fail(503, "SMS_UNAVAILABLE")).mockResolvedValueOnce(ok({ message, balance: 9930 }));

      const result = await retrying.sms.send({ from: "Acme", to: "+46701234567", message: "Hi" });

      expect(fetchSpy).toHaveBeenCalledTimes(2);
      expect(sent(fetchSpy, 1).headers["Idempotency-Key"]).toBe(sent(fetchSpy, 0).headers["Idempotency-Key"]);
      expect(result.data.balance).toBe(9930);
    });

    it.each([
      [{ from: "", to: "+46701234567", message: "Hi" }, "from is required"],
      [{ from: "Acme", to: "", message: "Hi" }, "to is required"],
      [{ from: "Acme", to: "+46701234567", message: "" }, "message is required"],
    ])("rejects %o before sending", async (params, error) => {
      await expect(client.sms.send(params)).rejects.toThrow(error);
      expect(fetchSpy).not.toHaveBeenCalled();
    });
  });

  it("reads the account", async () => {
    fetchSpy.mockResolvedValueOnce(ok({ balance: 10000 }));

    await client.sms.account();

    expect(sent(fetchSpy)).toMatchObject({ url: P, method: "GET" });
  });

  it("lists messages with no query by default, and passes the page size and cursor", async () => {
    fetchSpy.mockResolvedValueOnce(ok({ items: [message], nextCursor: null }));
    fetchSpy.mockResolvedValueOnce(ok({ items: [], nextCursor: null }));

    await client.sms.listMessages();
    await client.sms.listMessages({ limit: 20, cursor: "sms_9" });

    expect(sent(fetchSpy, 0).url).toBe(`${P}/messages`);
    expect(sent(fetchSpy, 1).url).toBe(`${P}/messages?limit=20&cursor=sms_9`);
  });

  it("reads one message and refuses an empty id", async () => {
    fetchSpy.mockResolvedValueOnce(ok(message));

    await client.sms.getMessage("sms_1");

    expect(sent(fetchSpy).url).toBe(`${P}/messages/sms_1`);
    await expect(client.sms.getMessage("")).rejects.toThrow("messageId is required");
  });

  describe("senders", () => {
    it("lists, creates and deletes them", async () => {
      fetchSpy.mockResolvedValueOnce(ok([sender]));
      fetchSpy.mockResolvedValueOnce(ok(sender, 201));
      fetchSpy.mockResolvedValueOnce(ok(null));

      await client.sms.listSenders();
      await client.sms.createSender({ name: "Acme", purpose: "Order confirmations for Acme customers" });
      const deleted = await client.sms.deleteSender("snd_1");

      expect(sent(fetchSpy, 0)).toMatchObject({ url: `${P}/senders`, method: "GET" });
      expect(sent(fetchSpy, 1)).toMatchObject({
        url: `${P}/senders`,
        method: "POST",
        body: { name: "Acme", purpose: "Order confirmations for Acme customers" },
      });
      expect(sent(fetchSpy, 2)).toMatchObject({ url: `${P}/senders/snd_1`, method: "DELETE" });
      expect(deleted).toBeUndefined();
    });

    it("asks for a review of an automatic rejection", async () => {
      fetchSpy.mockResolvedValueOnce(ok({ ...sender, status: "REJECTED", reviewTicketId: "tkt_1" }, 201));

      const result = await client.sms.requestSenderReview("snd_1", { message: "Acme AB owns this trademark." });

      expect(sent(fetchSpy)).toMatchObject({
        url: `${P}/senders/snd_1/review-request`,
        method: "POST",
        body: { message: "Acme AB owns this trademark." },
      });
      expect(result.data.reviewTicketId).toBe("tkt_1");
    });

    it("refuses missing arguments before sending", async () => {
      await expect(client.sms.createSender({ name: "", purpose: "x" })).rejects.toThrow("name is required");
      await expect(client.sms.createSender({ name: "Acme", purpose: "" })).rejects.toThrow("purpose is required");
      await expect(client.sms.requestSenderReview("", { message: "x" })).rejects.toThrow("senderId is required");
      await expect(client.sms.requestSenderReview("snd_1", { message: "" })).rejects.toThrow("message is required");
      await expect(client.sms.deleteSender("")).rejects.toThrow("senderId is required");
      expect(fetchSpy).not.toHaveBeenCalled();
    });
  });

  describe("top-ups", () => {
    it("lists, previews and buys credit", async () => {
      fetchSpy.mockResolvedValueOnce(ok({ items: [], nextCursor: null }));
      fetchSpy.mockResolvedValueOnce(ok({ amount: 10000, tax: 2500, total: 12500, creditApplied: 0, charged: 12500, currency: "SEK" }));
      fetchSpy.mockResolvedValueOnce(ok({ id: "tu_1", status: "PAID" }, 201));

      await client.sms.listTopUps({ limit: 5 });
      await client.sms.previewTopUp({ amount: 10000 });
      await client.sms.createTopUp({ amount: 10000 });

      expect(sent(fetchSpy, 0)).toMatchObject({ url: `${P}/top-ups?limit=5`, method: "GET" });
      expect(sent(fetchSpy, 1)).toMatchObject({ url: `${P}/top-ups/preview?amount=10000`, method: "GET" });
      expect(sent(fetchSpy, 2)).toMatchObject({ url: `${P}/top-ups`, method: "POST", body: { amount: 10000 } });
    });

    it("does not retry buying credit after a 5xx, since the card may have been charged", async () => {
      const retrying = new Cosmoner({ apiKey: "key-123", projectId: "proj-1", baseUrl: API, maxRetries: 2 });
      fetchSpy.mockResolvedValueOnce(fail(502, "BAD_GATEWAY"));

      await expect(retrying.sms.createTopUp({ amount: 10000 })).rejects.toThrow();
      expect(fetchSpy).toHaveBeenCalledTimes(1);
    });

    it.each([0, -5, 1.5, Number.NaN])("refuses an amount of %s", async (amount) => {
      await expect(client.sms.createTopUp({ amount })).rejects.toThrow("amount must be a positive integer");
      await expect(client.sms.previewTopUp({ amount })).rejects.toThrow("amount must be a positive integer");
      expect(fetchSpy).not.toHaveBeenCalled();
    });
  });

  describe("setAutoTopUp", () => {
    it("puts the settings", async () => {
      fetchSpy.mockResolvedValueOnce(ok({ balance: 10000 }));

      await client.sms.setAutoTopUp({ enabled: true, threshold: 2000, amount: 10000 });

      expect(sent(fetchSpy)).toMatchObject({
        url: `${P}/auto-top-up`,
        method: "PUT",
        body: { enabled: true, threshold: 2000, amount: 10000 },
      });
    });

    it("turns it off with nothing else", async () => {
      fetchSpy.mockResolvedValueOnce(ok({ balance: 10000 }));

      await client.sms.setAutoTopUp({ enabled: false });

      expect(sent(fetchSpy).body).toEqual({ enabled: false });
    });

    it("requires a threshold and amount when enabling it", async () => {
      await expect(client.sms.setAutoTopUp({ enabled: true, amount: 10000 })).rejects.toThrow(
        "threshold is required when enabled"
      );
      await expect(client.sms.setAutoTopUp({ enabled: true, threshold: 0 })).rejects.toThrow(
        "amount is required when enabled"
      );
      await expect(client.sms.setAutoTopUp({ enabled: true, threshold: -1, amount: 10 })).rejects.toThrow(
        "threshold must be a non-negative integer"
      );
      expect(fetchSpy).not.toHaveBeenCalled();
    });
  });

  it("uses the project a call names over the client default", async () => {
    fetchSpy.mockResolvedValueOnce(ok([]));

    await client.sms.listSenders({ projectId: "proj-2" });

    expect(sent(fetchSpy).url).toBe(`${API}/v1/projects/proj-2/sms/senders`);
  });
});
