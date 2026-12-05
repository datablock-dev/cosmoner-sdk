<?php

declare(strict_types=1);

namespace Cosmoner\Sdk;

use InvalidArgumentException;

/**
 * SMS for a project: text messages sent from its prepaid balance, the sender
 * names they go out under, and the credit that pays for them.
 *
 * Reads need `sms:read`, and sending and managing senders `sms:write`. Buying
 * credit charges the project's card, so `createTopUp()` and `setAutoTopUp()`
 * need `billing:write` instead, and `previewTopUp()` `billing:read`. Answers
 * 404 throughout while SMS is not enabled for the project.
 *
 * Amounts are whole minor units (öre or cents) of `currency`, before VAT
 * unless a field says otherwise. The API returns more fields than the shapes
 * below declare.
 *
 * @phpstan-type SmsTopUp array{
 *     id: string,
 *     trigger: 'MANUAL'|'AUTO',
 *     status: 'PENDING'|'PAID'|'FAILED'|'VOID',
 *     amount: int,
 *     currency: string,
 *     failureReason: ?string,
 *     failureCode: ?string,
 *     createdAt: string,
 *     paidAt: ?string,
 *     paymentUrl: ?string,
 *     invoiceUrl: ?string,
 *     tax: ?int,
 *     total: ?int,
 *     ...
 * }
 * @phpstan-type SmsAccount array{
 *     balance: int,
 *     currency: ?string,
 *     autoTopUp: array{enabled: bool, threshold: ?int, amount: ?int, failedAt: ?string, ...},
 *     dailyPartLimit: int,
 *     dailyPartsUsed: int,
 *     dailyWindowResetsAt: ?string,
 *     suspended: bool,
 *     pendingTopUp: ?SmsTopUp,
 *     prices: list<array{country: string, name: string, pricePerPart: int, ...}>,
 *     topUpBounds: array{min: int, max: int, thresholdMax: int, ...},
 *     priceCurrency: string,
 *     ...
 * }
 * @phpstan-type SmsMessage array{
 *     id: string,
 *     from: string,
 *     to: string,
 *     country: string,
 *     parts: int,
 *     price: int,
 *     currency: string,
 *     status: 'SENDING'|'SENT'|'DELIVERED'|'FAILED'|'UNKNOWN',
 *     failureReason: ?string,
 *     failureCode: ?string,
 *     createdAt: string,
 *     deliveredAt: ?string,
 *     ...
 * }
 * @phpstan-type SmsSender array{
 *     id: string,
 *     name: string,
 *     status: 'PENDING'|'APPROVED'|'REJECTED',
 *     purpose: string,
 *     rejectionReason: ?string,
 *     createdAt: string,
 *     reviewedAt: ?string,
 *     revokedAt: ?string,
 *     reviewedAutomatically: bool,
 *     reviewTicketId: ?string,
 *     ...
 * }
 * @phpstan-type SmsTopUpPreview array{
 *     amount: int,
 *     tax: ?int,
 *     total: ?int,
 *     creditApplied: int,
 *     charged: ?int,
 *     currency: string,
 *     ...
 * }
 * @phpstan-type SmsMessagePage array{items: list<SmsMessage>, nextCursor: ?string}
 * @phpstan-type SmsTopUpPage array{items: list<SmsTopUp>, nextCursor: ?string}
 */
class SmsService
{
    /** Binds the namespace to the client's transport and resolved configuration. */
    public function __construct(
        private readonly Transport $transport,
        private readonly Config $config,
    ) {
    }

    /**
     * Reads the balance, auto top-up, daily limit and per-destination prices.
     *
     * @return array{success: true, data: SmsAccount}
     *
     * @throws CosmonerError On API errors.
     */
    public function account(?string $projectId = null): array
    {
        /** @var array{success: true, data: SmsAccount} */
        return $this->transport->request('GET', $this->basePath($projectId));
    }

    /**
     * Sends one SMS, paid for from the balance, with the message and the balance left.
     *
     * Safe to retry: every send carries an idempotency key, so a timeout or 5xx
     * is retried, and a repeat returns the message already sent rather than
     * sending and charging again. Pass `$idempotencyKey` (1 to 255 printable
     * ASCII characters) to extend that across calls; reusing one for different
     * content is a 409.
     *
     * @param string $from    An approved sender name of the project.
     * @param string $to      The recipient's mobile number in E.164, such as `+46701234567`.
     * @param string $message Longer texts are sent as several parts, up to six, each charged.
     *
     * @return array{success: true, data: array{message: SmsMessage, balance: int}}
     *
     * @throws CosmonerError On API errors.
     * @throws InvalidArgumentException On invalid input.
     */
    public function send(
        string $from,
        string $to,
        string $message,
        ?string $idempotencyKey = null,
        ?string $projectId = null,
    ): array {
        self::requireValue('from', $from);
        self::requireValue('to', $to);
        self::requireValue('message', $message);

        /** @var array{success: true, data: array{message: SmsMessage, balance: int}} */
        return $this->transport->request(
            'POST',
            $this->basePath($projectId) . '/messages',
            ['from' => $from, 'to' => $to, 'message' => $message],
            [],
            $idempotencyKey === '' ? null : $idempotencyKey,
            true,
        );
    }

    /**
     * Lists one page of sent messages, newest first.
     *
     * @param ?int    $limit  1–100; the API defaults to 50.
     * @param ?string $cursor `nextCursor` from the previous page.
     *
     * @return array{success: true, data: SmsMessagePage}
     *
     * @throws CosmonerError On API errors.
     */
    public function listMessages(?int $limit = null, ?string $cursor = null, ?string $projectId = null): array
    {
        /** @var array{success: true, data: SmsMessagePage} */
        return $this->transport->request(
            'GET',
            $this->basePath($projectId) . '/messages',
            null,
            self::pageQuery($limit, $cursor),
        );
    }

    /**
     * Reads one message, with its delivery status.
     *
     * @return array{success: true, data: SmsMessage}
     *
     * @throws CosmonerError On API errors.
     * @throws InvalidArgumentException On invalid input.
     */
    public function getMessage(string $messageId, ?string $projectId = null): array
    {
        self::requireValue('messageId', $messageId);

        /** @var array{success: true, data: SmsMessage} */
        return $this->transport->request(
            'GET',
            $this->basePath($projectId) . '/messages/' . rawurlencode($messageId),
        );
    }

    /**
     * Lists the project's sender names, at every stage of review.
     *
     * @return array{success: true, data: list<SmsSender>}
     *
     * @throws CosmonerError On API errors.
     */
    public function listSenders(?string $projectId = null): array
    {
        /** @var array{success: true, data: list<SmsSender>} */
        return $this->transport->request('GET', $this->basePath($projectId) . '/senders');
    }

    /**
     * Asks for a sender name.
     *
     * A name that fits the project's verified domains may be approved or
     * rejected at once; otherwise it waits as `PENDING` for a person. Only an
     * `APPROVED` name can send.
     *
     * @param string $name    What recipients see: a letter, then 2 to 10 letters or digits.
     * @param string $purpose Who the name stands for and what will be sent, 10 to 500 characters.
     *
     * @return array{success: true, data: SmsSender}
     *
     * @throws CosmonerError On API errors.
     * @throws InvalidArgumentException On invalid input.
     */
    public function createSender(string $name, string $purpose, ?string $projectId = null): array
    {
        self::requireValue('name', $name);
        self::requireValue('purpose', $purpose);

        /** @var array{success: true, data: SmsSender} */
        return $this->transport->request(
            'POST',
            $this->basePath($projectId) . '/senders',
            ['name' => $name, 'purpose' => $purpose],
        );
    }

    /**
     * Asks a person to review a name that was rejected automatically.
     *
     * Opens a support ticket and returns the sender with `reviewTicketId` set.
     * 409 when the name was not rejected automatically, or a review was
     * already asked for.
     *
     * @param string $message Whose the name is and how the project is connected to it,
     *                        20 to 2,000 characters.
     *
     * @return array{success: true, data: SmsSender}
     *
     * @throws CosmonerError On API errors.
     * @throws InvalidArgumentException On invalid input.
     */
    public function requestSenderReview(string $senderId, string $message, ?string $projectId = null): array
    {
        self::requireValue('senderId', $senderId);
        self::requireValue('message', $message);

        /** @var array{success: true, data: SmsSender} */
        return $this->transport->request(
            'POST',
            $this->basePath($projectId) . '/senders/' . rawurlencode($senderId) . '/review-request',
            ['message' => $message],
        );
    }

    /**
     * Removes a pending or approved sender name; nothing more can be sent under it.
     *
     * A rejected name stays on the project: deleting one is a 409.
     *
     * @throws CosmonerError On API errors.
     * @throws InvalidArgumentException On invalid input.
     */
    public function deleteSender(string $senderId, ?string $projectId = null): void
    {
        self::requireValue('senderId', $senderId);

        $this->transport->request('DELETE', $this->basePath($projectId) . '/senders/' . rawurlencode($senderId));
    }

    /**
     * Lists one page of top-ups, newest first, paged like `listMessages()`.
     *
     * @return array{success: true, data: SmsTopUpPage}
     *
     * @throws CosmonerError On API errors.
     */
    public function listTopUps(?int $limit = null, ?string $cursor = null, ?string $projectId = null): array
    {
        /** @var array{success: true, data: SmsTopUpPage} */
        return $this->transport->request(
            'GET',
            $this->basePath($projectId) . '/top-ups',
            null,
            self::pageQuery($limit, $cursor),
        );
    }

    /**
     * Prices a top-up without buying it: the tax, any account credit, and what the card would be charged.
     *
     * @return array{success: true, data: SmsTopUpPreview}
     *
     * @throws CosmonerError On API errors.
     * @throws InvalidArgumentException On invalid input.
     */
    public function previewTopUp(int $amount, ?string $projectId = null): array
    {
        self::requireAmount('amount', $amount);

        /** @var array{success: true, data: SmsTopUpPreview} */
        return $this->transport->request(
            'GET',
            $this->basePath($projectId) . '/top-ups/preview',
            null,
            ['amount' => $amount],
        );
    }

    /**
     * Buys credit now, charging the project's card.
     *
     * The top-up comes back `PAID`, or `PENDING` with a `paymentUrl` when the
     * card asks for confirmation. Not retried on a timeout or 5xx, since the
     * charge may have gone through: check `listTopUps()` before trying again.
     *
     * @return array{success: true, data: SmsTopUp}
     *
     * @throws CosmonerError On API errors.
     * @throws InvalidArgumentException On invalid input.
     */
    public function createTopUp(int $amount, ?string $projectId = null): array
    {
        self::requireAmount('amount', $amount);

        /** @var array{success: true, data: SmsTopUp} */
        return $this->transport->request('POST', $this->basePath($projectId) . '/top-ups', ['amount' => $amount]);
    }

    /**
     * Turns automatic top-ups on or off and returns the account as it now stands.
     *
     * While on, a send that leaves the balance below `$threshold` buys
     * `$amount` more, charging the project's card. Both are required to enable
     * it, and `$amount` must be greater than `$threshold`.
     *
     * @return array{success: true, data: SmsAccount}
     *
     * @throws CosmonerError On API errors.
     * @throws InvalidArgumentException On invalid input.
     */
    public function setAutoTopUp(
        bool $enabled,
        ?int $threshold = null,
        ?int $amount = null,
        ?string $projectId = null,
    ): array {
        if ($enabled && $threshold === null) {
            throw new InvalidArgumentException('threshold is required when enabled');
        }
        if ($enabled && $amount === null) {
            throw new InvalidArgumentException('amount is required when enabled');
        }

        $body = ['enabled' => $enabled];
        if ($threshold !== null) {
            self::requireAmount('threshold', $threshold, true);
            $body['threshold'] = $threshold;
        }
        if ($amount !== null) {
            self::requireAmount('amount', $amount);
            $body['amount'] = $amount;
        }

        /** @var array{success: true, data: SmsAccount} */
        return $this->transport->request('PUT', $this->basePath($projectId) . '/auto-top-up', $body);
    }

    /** Builds the collection route for the resolved project. */
    private function basePath(?string $projectId): string
    {
        return '/v1/projects/' . $this->config->resolveProjectId($projectId) . '/sms';
    }

    /** Rejects an empty required argument before anything is sent. */
    private static function requireValue(string $field, string $value): void
    {
        if ($value === '') {
            throw new InvalidArgumentException("{$field} is required");
        }
    }

    /** Rejects an amount the API could never accept. */
    private static function requireAmount(string $field, int $value, bool $allowZero = false): void
    {
        if ($value < ($allowZero ? 0 : 1)) {
            $kind = $allowZero ? 'non-negative' : 'positive';
            throw new InvalidArgumentException("{$field} must be a {$kind} integer");
        }
    }

    /**
     * The page size and cursor both lists take, leaving out the absent ones.
     *
     * @return array<string, int|string>
     */
    private static function pageQuery(?int $limit, ?string $cursor): array
    {
        $query = [];
        if ($limit !== null) {
            $query['limit'] = $limit;
        }
        if ($cursor !== null && $cursor !== '') {
            $query['cursor'] = $cursor;
        }

        return $query;
    }
}
