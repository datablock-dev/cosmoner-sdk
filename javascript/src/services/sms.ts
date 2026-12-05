/* eslint-disable require-await -- Every method here validates its arguments before
   reaching the transport. Keeping them `async` makes a bad argument reject the
   returned promise rather than throw synchronously, so one `.catch()` covers both
   client-side and server-side failures. */

/**
 * SMS service namespace — sending text messages from a project's prepaid
 * balance, the sender names they go out under, and the credit that pays for
 * them.
 */

import { resolveProjectId, type ResolvedConfig } from "../config";
import type { Transport } from "../transport";

/** Where a message is. `UNKNOWN` means the provider never answered; it is settled later. */
export type SmsMessageStatus = "SENDING" | "SENT" | "DELIVERED" | "FAILED" | "UNKNOWN";

/** Where a sender name is in its review. */
export type SmsSenderStatus = "PENDING" | "APPROVED" | "REJECTED";

/** Where a top-up's payment is. */
export type SmsTopUpStatus = "PENDING" | "PAID" | "FAILED" | "VOID";

/** Who started a top-up: someone buying credit, or the auto top-up. */
export type SmsTopUpTrigger = "MANUAL" | "AUTO";

/**
 * Amounts throughout are whole minor units of `currency` (öre or cents),
 * before VAT unless a field says otherwise.
 */
export interface SmsTopUp {
  id: string;
  trigger: SmsTopUpTrigger;
  status: SmsTopUpStatus;
  amount: number;
  currency: string;
  failureReason: string | null;
  /** The stable code for `failureReason`. Null unless `FAILED` or `VOID`. */
  failureCode: string | null;
  createdAt: string;
  paidAt: string | null;
  /** Where to pay a `PENDING` top-up, such as one whose card asked for confirmation. Null otherwise. */
  paymentUrl: string | null;
  /** The paid invoice's page. Null unless `PAID`. */
  invoiceUrl: string | null;
  /** The tax on the invoice: VAT where it applies, 0 under reverse charge. Null until the invoice is finalized. */
  tax: number | null;
  /** `amount` plus `tax`. Null with `tax`. */
  total: number | null;
}

/** The project's SMS balance, limits and prices. */
export interface SmsAccount {
  /** Minor units of `currency`. */
  balance: number;
  /** Null until the first top-up; the project's billing currency after. */
  currency: string | null;
  autoTopUp: {
    enabled: boolean;
    threshold: number | null;
    amount: number | null;
    /** When the last automatic top-up's payment failed. While set, none is attempted. */
    failedAt: string | null;
  };
  dailyPartLimit: number;
  /** Parts sent in the current day's window. */
  dailyPartsUsed: number;
  /** When the current day's window closes and `dailyPartsUsed` starts again. Null while none is open. */
  dailyWindowResetsAt: string | null;
  suspended: boolean;
  /** A top-up waiting for payment, if any. */
  pendingTopUp: SmsTopUp | null;
  /** What one part costs per destination, in `priceCurrency`. */
  prices: Array<{ country: string; name: string; pricePerPart: number }>;
  /** The smallest and largest top-up, and the highest auto top-up threshold, in `priceCurrency`. */
  topUpBounds: { min: number; max: number; thresholdMax: number };
  priceCurrency: string;
}

/** One message in the project's log. */
export interface SmsMessage {
  id: string;
  /** The sender name it went out under. */
  from: string;
  /** The recipient, in E.164. */
  to: string;
  country: string;
  /** How many parts the text was split into; each is charged. */
  parts: number;
  /** What it cost, in minor units of `currency`. */
  price: number;
  currency: string;
  status: SmsMessageStatus;
  /** Why it `FAILED`, or why its outcome is `UNKNOWN`. Null otherwise. */
  failureReason: string | null;
  /** The stable code for `failureReason`. Null whenever it is. */
  failureCode: string | null;
  createdAt: string;
  deliveredAt: string | null;
}

/** A name messages can be sent under. Only an `APPROVED` one can send. */
export interface SmsSender {
  id: string;
  name: string;
  status: SmsSenderStatus;
  purpose: string;
  rejectionReason: string | null;
  createdAt: string;
  reviewedAt: string | null;
  /** When an approval was withdrawn; the status is then `REJECTED`. */
  revokedAt: string | null;
  /** True when the name was approved or rejected on request, from the project's verified domains, rather than by a person. */
  reviewedAutomatically: boolean;
  /** The support ticket asking a person to review an automatic rejection. Null until one is opened. */
  reviewTicketId: string | null;
}

/** What buying an amount of credit would charge. Minor units of `currency`. */
export interface SmsTopUpPreview {
  /** The credit bought, before tax: what the balance grows by. */
  amount: number;
  /** The tax that would be added. Null when the project's tax location is not known yet. */
  tax: number | null;
  /** `amount` plus `tax`. Null with `tax`. */
  total: number | null;
  /** Account credit applied before the card is charged. 0 when none. */
  creditApplied: number;
  /** What the card would be charged: `total` less `creditApplied`. Null with `tax`. */
  charged: number | null;
  currency: string;
}

/** One page of the message log or the top-up history, newest first. */
export interface SmsPage<T> {
  items: T[];
  /** Pass back as `cursor` for the next page; null on the last one. */
  nextCursor: string | null;
}

/** What a send returns. */
export interface SmsSendResult {
  message: SmsMessage;
  /** The balance after this message was paid for. */
  balance: number;
}

interface Envelope<T> {
  success: true;
  data: T;
}

/** Options accepted by every method, for working across projects. */
export interface ProjectScopedParams {
  /** Overrides the client-level default project for this call. */
  projectId?: string;
}

/** Arguments accepted by `client.sms.send()`. */
export interface SendSmsParams extends ProjectScopedParams {
  /** An approved sender name of this project. */
  from: string;
  /** The recipient's mobile number in E.164, such as `+46701234567`. */
  to: string;
  /** The text. Longer texts are sent as several parts, up to six, each charged. */
  message: string;
  /**
   * Makes the send safe to repeat: a send reusing a key returns the message
   * the first one sent, without sending or charging again. 1 to 255 printable
   * ASCII characters. Left out, the client generates one per call.
   */
  idempotencyKey?: string;
}

/** Arguments accepted by `client.sms.listMessages()` and `listTopUps()`. */
export interface ListSmsParams extends ProjectScopedParams {
  /** Page size, 1 to 100. The API defaults to 50. */
  limit?: number;
  /** The previous page's `nextCursor`. */
  cursor?: string;
}

/** Arguments accepted by `client.sms.createSender()`. */
export interface CreateSmsSenderParams extends ProjectScopedParams {
  /** What recipients see as the sender: a letter, then 2 to 10 letters or digits. */
  name: string;
  /** Who the name stands for and what will be sent, for the review. 10 to 500 characters. */
  purpose: string;
}

/** Arguments accepted by `client.sms.requestSenderReview()`. */
export interface RequestSmsSenderReviewParams extends ProjectScopedParams {
  /** Why the project may use the name: whose it is, and how the project is connected to it. 20 to 2,000 characters. */
  message: string;
}

/** Arguments accepted by `client.sms.previewTopUp()` and `createTopUp()`. */
export interface SmsTopUpParams extends ProjectScopedParams {
  /** The credit, in minor units of the project's billing currency, before VAT. */
  amount: number;
}

/** Arguments accepted by `client.sms.setAutoTopUp()`. */
export interface SetSmsAutoTopUpParams extends ProjectScopedParams {
  enabled: boolean;
  /** Top up when a send leaves the balance below this. Required when enabled. */
  threshold?: number;
  /** How much to buy each time; more than `threshold`. Required when enabled. */
  amount?: number;
}

export type GetSmsAccountResponse = Envelope<SmsAccount>;
export type SendSmsResponse = Envelope<SmsSendResult>;
export type ListSmsMessagesResponse = Envelope<SmsPage<SmsMessage>>;
export type GetSmsMessageResponse = Envelope<SmsMessage>;
export type ListSmsSendersResponse = Envelope<SmsSender[]>;
export type CreateSmsSenderResponse = Envelope<SmsSender>;
export type ListSmsTopUpsResponse = Envelope<SmsPage<SmsTopUp>>;
export type PreviewSmsTopUpResponse = Envelope<SmsTopUpPreview>;
export type CreateSmsTopUpResponse = Envelope<SmsTopUp>;
export type RequestSmsSenderReviewResponse = Envelope<SmsSender>;

/** Rejects an amount the API could never accept, before it is sent. */
function requireAmount(field: string, value: unknown, allowZero = false): void {
  if (typeof value !== "number" || !Number.isInteger(value) || value < (allowZero ? 0 : 1)) {
    throw new Error(`${field} must be a ${allowZero ? "non-negative" : "positive"} integer`);
  }
}

/**
 * SMS for a project. Reads need `sms:read`, and sending and managing senders
 * `sms:write`. Buying credit charges the project's card, so `createTopUp()`
 * and `setAutoTopUp()` need `billing:write` instead, and `previewTopUp()`
 * `billing:read`. Answers 404 throughout while SMS is not enabled for the
 * project.
 */
export class SmsService {
  constructor(
    private readonly transport: Transport,
    private readonly config: ResolvedConfig
  ) {}

  /** Reads the project's balance, auto top-up, daily limit and per-destination prices. */
  async account(params: ProjectScopedParams = {}): Promise<GetSmsAccountResponse> {
    return this.transport.request<GetSmsAccountResponse>("GET", this.basePath(params.projectId));
  }

  /**
   * Sends one SMS, paid for from the balance before it goes out, and resolves
   * with the message and the balance left.
   *
   * Safe to retry: every send carries an idempotency key, so a timeout or 5xx
   * is retried, and a repeat returns the message already sent rather than
   * sending and charging again. Pass your own `idempotencyKey` to extend that
   * across calls or processes; reusing one for different content is a 409.
   */
  async send(params: SendSmsParams): Promise<SendSmsResponse> {
    if (!params?.from) throw new Error("from is required");
    if (!params.to) throw new Error("to is required");
    if (!params.message) throw new Error("message is required");
    return this.transport.request<SendSmsResponse>("POST", `${this.basePath(params.projectId)}/messages`, {
      body: { from: params.from, to: params.to, message: params.message },
      idempotencyKey: params.idempotencyKey || undefined,
      retryNonIdempotent: true,
    });
  }

  /** Lists one page of sent messages, newest first. */
  async listMessages(params: ListSmsParams = {}): Promise<ListSmsMessagesResponse> {
    return this.transport.request<ListSmsMessagesResponse>("GET", `${this.basePath(params.projectId)}/messages`, {
      query: pageQuery(params),
    });
  }

  /** Reads one message, with its delivery status. */
  async getMessage(messageId: string, params: ProjectScopedParams = {}): Promise<GetSmsMessageResponse> {
    if (!messageId) throw new Error("messageId is required");
    return this.transport.request<GetSmsMessageResponse>(
      "GET",
      `${this.basePath(params.projectId)}/messages/${encodeURIComponent(messageId)}`
    );
  }

  /** Lists the project's sender names, at every stage of review. */
  async listSenders(params: ProjectScopedParams = {}): Promise<ListSmsSendersResponse> {
    return this.transport.request<ListSmsSendersResponse>("GET", `${this.basePath(params.projectId)}/senders`);
  }

  /**
   * Asks for a sender name. A name that fits the project's verified domains
   * may be approved or rejected at once; otherwise it waits as `PENDING` for
   * a person. Only an `APPROVED` name can send.
   */
  async createSender(params: CreateSmsSenderParams): Promise<CreateSmsSenderResponse> {
    if (!params?.name) throw new Error("name is required");
    if (!params.purpose) throw new Error("purpose is required");
    return this.transport.request<CreateSmsSenderResponse>("POST", `${this.basePath(params.projectId)}/senders`, {
      body: { name: params.name, purpose: params.purpose },
    });
  }

  /**
   * Asks a person to review a name that was rejected automatically. Opens a
   * support ticket and resolves with the sender, its `reviewTicketId` set.
   * 409 when the name was not rejected automatically, or a review was already
   * asked for.
   */
  async requestSenderReview(
    senderId: string,
    params: RequestSmsSenderReviewParams
  ): Promise<RequestSmsSenderReviewResponse> {
    if (!senderId) throw new Error("senderId is required");
    if (!params?.message) throw new Error("message is required");
    return this.transport.request<RequestSmsSenderReviewResponse>(
      "POST",
      `${this.basePath(params.projectId)}/senders/${encodeURIComponent(senderId)}/review-request`,
      { body: { message: params.message } }
    );
  }

  /**
   * Removes a pending or approved sender name; nothing more can be sent under
   * it. A rejected name stays on the project: deleting one is a 409.
   */
  async deleteSender(senderId: string, params: ProjectScopedParams = {}): Promise<void> {
    if (!senderId) throw new Error("senderId is required");
    await this.transport.request<unknown>(
      "DELETE",
      `${this.basePath(params.projectId)}/senders/${encodeURIComponent(senderId)}`
    );
  }

  /** Lists one page of top-ups, newest first. */
  async listTopUps(params: ListSmsParams = {}): Promise<ListSmsTopUpsResponse> {
    return this.transport.request<ListSmsTopUpsResponse>("GET", `${this.basePath(params.projectId)}/top-ups`, {
      query: pageQuery(params),
    });
  }

  /** Prices a top-up without buying it: the tax, any account credit, and what the card would be charged. */
  async previewTopUp(params: SmsTopUpParams): Promise<PreviewSmsTopUpResponse> {
    requireAmount("amount", params?.amount);
    return this.transport.request<PreviewSmsTopUpResponse>(
      "GET",
      `${this.basePath(params.projectId)}/top-ups/preview`,
      { query: { amount: params.amount } }
    );
  }

  /**
   * Buys credit now, charging the project's card. The top-up comes back
   * `PAID`, or `PENDING` with a `paymentUrl` when the card asks for
   * confirmation. Not retried on a timeout or 5xx, since the charge may have
   * gone through: check `listTopUps()` before trying again.
   */
  async createTopUp(params: SmsTopUpParams): Promise<CreateSmsTopUpResponse> {
    requireAmount("amount", params?.amount);
    return this.transport.request<CreateSmsTopUpResponse>("POST", `${this.basePath(params.projectId)}/top-ups`, {
      body: { amount: params.amount },
    });
  }

  /**
   * Turns automatic top-ups on or off, and resolves with the account as it
   * now stands. While on, a send that leaves the balance below `threshold`
   * buys `amount` more, charging the project's card.
   */
  async setAutoTopUp(params: SetSmsAutoTopUpParams): Promise<GetSmsAccountResponse> {
    if (typeof params?.enabled !== "boolean") throw new Error("enabled must be a boolean");
    if (params.enabled) {
      if (params.threshold === undefined) throw new Error("threshold is required when enabled");
      if (params.amount === undefined) throw new Error("amount is required when enabled");
    }
    if (params.threshold !== undefined) requireAmount("threshold", params.threshold, true);
    if (params.amount !== undefined) requireAmount("amount", params.amount);
    return this.transport.request<GetSmsAccountResponse>("PUT", `${this.basePath(params.projectId)}/auto-top-up`, {
      body: { enabled: params.enabled, threshold: params.threshold, amount: params.amount },
    });
  }

  /** Builds the collection route for the resolved project. */
  private basePath(projectId?: string): string {
    return `/v1/projects/${resolveProjectId(this.config, projectId)}/sms`;
  }
}

/** The page size and cursor both lists take, leaving out the absent ones. */
function pageQuery(params: ListSmsParams): Record<string, string | number | undefined> {
  return { limit: params.limit, cursor: params.cursor || undefined };
}
