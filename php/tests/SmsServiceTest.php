<?php

declare(strict_types=1);

namespace Cosmoner\Sdk\Tests;

use Cosmoner\Sdk\Cosmoner;
use Cosmoner\Sdk\ServerError;
use InvalidArgumentException;
use PHPUnit\Framework\Attributes\DataProvider;
use PHPUnit\Framework\TestCase;

class SmsServiceTest extends TestCase
{
    private const BASE = 'https://api.test.dev/v1/projects/proj-1/sms';

    private Cosmoner $client;
    private FakeHttpClient $http;

    protected function setUp(): void
    {
        $this->http = new FakeHttpClient();
        $this->client = $this->clientWithRetries(0);
    }

    private function clientWithRetries(int $maxRetries): Cosmoner
    {
        return new Cosmoner('key-123', 'proj-1', 'https://api.test.dev', 30.0, $maxRetries, $this->http);
    }

    /** @return array<string, mixed> */
    private function messageFixture(): array
    {
        return [
            'id' => 'sms_1',
            'from' => 'Acme',
            'to' => '+46701234567',
            'country' => 'SE',
            'parts' => 1,
            'price' => 70,
            'currency' => 'SEK',
            'status' => 'SENDING',
            'failureReason' => null,
            'failureCode' => null,
            'createdAt' => '2026-12-01T09:00:00.000Z',
            'deliveredAt' => null,
        ];
    }

    /** @return array<string, mixed> */
    private function senderFixture(): array
    {
        return [
            'id' => 'snd_1',
            'name' => 'Acme',
            'status' => 'APPROVED',
            'purpose' => 'Order confirmations for Acme customers',
            'rejectionReason' => null,
            'createdAt' => '2026-12-01T09:00:00.000Z',
            'reviewedAt' => '2026-12-01T09:00:00.000Z',
            'revokedAt' => null,
            'reviewedAutomatically' => true,
            'reviewTicketId' => null,
        ];
    }

    /** @return array<string, mixed> */
    private function sentBody(int $index = 0): array
    {
        /** @var array<string, mixed> */
        return json_decode((string) $this->http->requests[$index]['body'], true);
    }

    public function testSendPostsTheMessage(): void
    {
        $sent = ['message' => $this->messageFixture(), 'balance' => 9930];
        $this->http->queueJson(201, ['success' => true, 'data' => $sent]);

        $result = $this->client->sms->send('Acme', '+46701234567', 'Your order shipped');

        $request = $this->http->requests[0];
        $this->assertSame(self::BASE . '/messages', $request['url']);
        $this->assertSame('POST', $request['method']);
        $this->assertSame(
            ['from' => 'Acme', 'to' => '+46701234567', 'message' => 'Your order shipped'],
            $this->sentBody(),
        );
        $this->assertNotEmpty($request['headers']['Idempotency-Key']);
        $this->assertSame($sent, $result['data']);
    }

    public function testSendUsesTheCallersIdempotencyKey(): void
    {
        $sent = ['message' => $this->messageFixture(), 'balance' => 0];
        $this->http->queueJson(200, ['success' => true, 'data' => $sent]);

        $this->client->sms->send('Acme', '+46701234567', 'Hi', idempotencyKey: 'order-42');

        $this->assertSame('order-42', $this->http->requests[0]['headers']['Idempotency-Key']);
    }

    public function testSendRetriesA5xxWithTheSameKey(): void
    {
        $this->http->queueJson(503, ['success' => false, 'error' => ['code' => 'SMS_UNAVAILABLE']]);
        $sent = ['message' => $this->messageFixture(), 'balance' => 9930];
        $this->http->queueJson(201, ['success' => true, 'data' => $sent]);

        $result = $this->clientWithRetries(1)->sms->send('Acme', '+46701234567', 'Hi');

        $this->assertCount(2, $this->http->requests);
        $this->assertSame(
            $this->http->requests[0]['headers']['Idempotency-Key'],
            $this->http->requests[1]['headers']['Idempotency-Key'],
        );
        $this->assertSame(9930, $result['data']['balance']);
    }

    public function testBuyingCreditIsNotRetriedAfterA5xx(): void
    {
        $this->http->queueJson(502, ['success' => false, 'error' => ['code' => 'BAD_GATEWAY']]);

        try {
            $this->clientWithRetries(2)->sms->createTopUp(10000);
            $this->fail('Expected a ServerError');
        } catch (ServerError) {
        }

        $this->assertCount(1, $this->http->requests);
    }

    /** @return array<string, array{string, string, string, string}> */
    public static function missingSendArguments(): array
    {
        return [
            'from' => ['', '+46701234567', 'Hi', 'from is required'],
            'to' => ['Acme', '', 'Hi', 'to is required'],
            'message' => ['Acme', '+46701234567', '', 'message is required'],
        ];
    }

    #[DataProvider('missingSendArguments')]
    public function testSendRejectsMissingArguments(string $from, string $to, string $message, string $error): void
    {
        $this->expectException(InvalidArgumentException::class);
        $this->expectExceptionMessage($error);

        $this->client->sms->send($from, $to, $message);
    }

    public function testReadsTheAccountAndMessages(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => ['balance' => 10000]]);
        $this->http->queueJson(200, ['success' => true, 'data' => ['items' => [], 'nextCursor' => null]]);
        $this->http->queueJson(200, ['success' => true, 'data' => ['items' => [], 'nextCursor' => null]]);
        $this->http->queueJson(200, ['success' => true, 'data' => $this->messageFixture()]);

        $this->client->sms->account();
        $this->client->sms->listMessages();
        $this->client->sms->listMessages(limit: 20, cursor: 'sms_9');
        $this->client->sms->getMessage('sms_1');

        $this->assertSame(self::BASE, $this->http->requests[0]['url']);
        $this->assertSame(self::BASE . '/messages', $this->http->requests[1]['url']);
        $this->assertSame(self::BASE . '/messages?limit=20&cursor=sms_9', $this->http->requests[2]['url']);
        $this->assertSame(self::BASE . '/messages/sms_1', $this->http->requests[3]['url']);
    }

    public function testManagesSenders(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => [$this->senderFixture()]]);
        $this->http->queueJson(201, ['success' => true, 'data' => $this->senderFixture()]);
        $reviewed = ['reviewTicketId' => 'tkt_1'] + $this->senderFixture();
        $this->http->queueJson(201, ['success' => true, 'data' => $reviewed]);
        $this->http->queueJson(200, ['success' => true, 'data' => null]);

        $this->client->sms->listSenders();
        $this->client->sms->createSender('Acme', 'Order confirmations for Acme customers');
        $reviewed = $this->client->sms->requestSenderReview('snd_1', 'Acme AB owns this trademark.');
        $this->client->sms->deleteSender('snd_1');

        $this->assertSame(
            ['name' => 'Acme', 'purpose' => 'Order confirmations for Acme customers'],
            $this->sentBody(1),
        );
        $this->assertSame(self::BASE . '/senders/snd_1/review-request', $this->http->requests[2]['url']);
        $this->assertSame(['message' => 'Acme AB owns this trademark.'], $this->sentBody(2));
        $this->assertSame('tkt_1', $reviewed['data']['reviewTicketId']);
        $this->assertSame('DELETE', $this->http->requests[3]['method']);
        $this->assertSame(self::BASE . '/senders/snd_1', $this->http->requests[3]['url']);
    }

    public function testRejectsEmptyIds(): void
    {
        $this->expectException(InvalidArgumentException::class);
        $this->expectExceptionMessage('senderId is required');

        $this->client->sms->deleteSender('');
    }

    public function testTopUps(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => ['items' => [], 'nextCursor' => null]]);
        $this->http->queueJson(200, ['success' => true, 'data' => ['amount' => 10000, 'tax' => 2500]]);
        $this->http->queueJson(201, ['success' => true, 'data' => ['id' => 'tu_1', 'status' => 'PAID']]);

        $this->client->sms->listTopUps(limit: 5);
        $this->client->sms->previewTopUp(10000);
        $this->client->sms->createTopUp(10000);

        $this->assertSame(self::BASE . '/top-ups?limit=5', $this->http->requests[0]['url']);
        $this->assertSame(self::BASE . '/top-ups/preview?amount=10000', $this->http->requests[1]['url']);
        $this->assertSame('POST', $this->http->requests[2]['method']);
        $this->assertSame(['amount' => 10000], $this->sentBody(2));
    }

    public function testRejectsAnAmountBelowOne(): void
    {
        $this->expectException(InvalidArgumentException::class);
        $this->expectExceptionMessage('amount must be a positive integer');

        $this->client->sms->createTopUp(0);
    }

    public function testSetsAutoTopUp(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => ['balance' => 0]]);
        $this->http->queueJson(200, ['success' => true, 'data' => ['balance' => 0]]);

        $this->client->sms->setAutoTopUp(true, threshold: 2000, amount: 10000);
        $this->client->sms->setAutoTopUp(false);

        $this->assertSame('PUT', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE . '/auto-top-up', $this->http->requests[0]['url']);
        $this->assertSame(['enabled' => true, 'threshold' => 2000, 'amount' => 10000], $this->sentBody(0));
        $this->assertSame(['enabled' => false], $this->sentBody(1));
    }

    public function testEnablingAutoTopUpNeedsAThreshold(): void
    {
        $this->expectException(InvalidArgumentException::class);
        $this->expectExceptionMessage('threshold is required when enabled');

        $this->client->sms->setAutoTopUp(true, amount: 10000);
    }

    public function testEnablingAutoTopUpNeedsAnAmount(): void
    {
        $this->expectException(InvalidArgumentException::class);
        $this->expectExceptionMessage('amount is required when enabled');

        $this->client->sms->setAutoTopUp(true, threshold: 0);
    }

    public function testUsesTheProjectACallNames(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => []]);

        $this->client->sms->listSenders('proj-2');

        $this->assertSame('https://api.test.dev/v1/projects/proj-2/sms/senders', $this->http->requests[0]['url']);
    }
}
