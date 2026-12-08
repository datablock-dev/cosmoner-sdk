<?php

declare(strict_types=1);

namespace Cosmoner\Sdk\Tests;

use Cosmoner\Sdk\Cosmoner;
use Cosmoner\Sdk\HttpResponse;
use Cosmoner\Sdk\NotFoundError;
use InvalidArgumentException;
use PHPUnit\Framework\TestCase;

class HostingServiceTest extends TestCase
{
    private const BASE = 'https://api.test.dev/v1/projects/proj-1/hosting/shared';

    private Cosmoner $client;
    private FakeHttpClient $http;

    protected function setUp(): void
    {
        $this->http = new FakeHttpClient();
        $this->client = new Cosmoner(
            'key-123',
            'proj-1',
            'https://api.test.dev',
            30.0,
            0,
            $this->http,
        );
    }

    /** @return array<string, mixed> */
    private function siteFixture(): array
    {
        return [
            'id' => 'site-1',
            'siteName' => 'blog',
            'phpVersion' => '8.3',
            'unixUser' => 'u_blog',
            'documentRoot' => '/var/www/u_blog/blog.cosmoner.com/public_html',
            'internalHostname' => 'blog.cosmoner.com',
            'url' => 'https://blog.cosmoner.com',
            'tier' => 'shared-xs',
            'sshEnabled' => false,
            'status' => 'ACTIVE',
            'sftpHost' => 'sftp.cosmoner.com',
            'sftpPort' => 2222,
            'createdAt' => '2026-09-01T12:00:00.000Z',
        ];
    }

    /** @return array<string, mixed> */
    private function accessFixture(): array
    {
        return [
            'username' => 'u_blog',
            'host' => 'sftp.cosmoner.com',
            'sftp' => ['port' => 2222],
            'ssh' => ['port' => 2222, 'enabled' => false],
        ];
    }

    public function testThrowsWhenSiteIdIsEmptyOnGet(): void
    {
        $this->expectException(InvalidArgumentException::class);
        $this->expectExceptionMessage('siteId is required');

        $this->client->hosting->get('');
    }

    public function testThrowsWhenSiteIdIsEmptyOnAccess(): void
    {
        $this->expectException(InvalidArgumentException::class);
        $this->expectExceptionMessage('siteId is required');

        $this->client->hosting->access('');
    }

    public function testRejectsInvalidInputWithoutSendingARequest(): void
    {
        try {
            $this->client->hosting->get('');
            $this->fail('Expected an InvalidArgumentException');
        } catch (InvalidArgumentException) {
            $this->assertSame(0, $this->http->callCount());
        }
    }

    public function testThrowsWhenNoProjectIdIsAvailable(): void
    {
        $scopeless = new Cosmoner('key-123', null, 'https://api.test.dev', 30.0, 0, $this->http);

        $this->expectException(InvalidArgumentException::class);
        $this->expectExceptionMessage('projectId is required');

        $scopeless->hosting->list();
    }

    public function testListsSites(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => [$this->siteFixture()]]);

        $result = $this->client->hosting->list();

        $this->assertSame([$this->siteFixture()], $result['data']);
        $this->assertSame('GET', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE, $this->http->requests[0]['url']);
    }

    public function testFetchesASiteWithoutAQueryStringByDefault(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => [...$this->siteFixture(), 'ready' => true]]);

        $result = $this->client->hosting->get('site-1');

        $this->assertTrue($result['data']['ready']);
        $this->assertSame(self::BASE . '/site-1', $this->http->requests[0]['url']);
    }

    public function testAsksForCredentialsWhenRequested(): void
    {
        $this->http->queueJson(200, [
            'success' => true,
            'data' => [...$this->siteFixture(), 'ready' => true, 'sftpPassword' => 's3cret'],
        ]);

        $result = $this->client->hosting->get('site-1', true);

        $this->assertSame('s3cret', $result['data']['sftpPassword']);
        $this->assertSame(self::BASE . '/site-1?credentials=true', $this->http->requests[0]['url']);
    }

    public function testFetchesAccessDetails(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => $this->accessFixture()]);

        $result = $this->client->hosting->access('site-1');

        $this->assertSame($this->accessFixture(), $result['data']);
        $this->assertSame('GET', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE . '/site-1/access', $this->http->requests[0]['url']);
    }

    public function testTargetsAnotherProjectPerCall(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => []]);

        $this->client->hosting->list('proj-2');

        $this->assertSame(
            'https://api.test.dev/v1/projects/proj-2/hosting/shared',
            $this->http->requests[0]['url'],
        );
    }

    public function testMapsA404OntoNotFoundError(): void
    {
        $this->http->queueJson(404, [
            'success' => false,
            'error' => ['code' => 'NOT_FOUND', 'message' => 'Site not found'],
        ]);

        $this->expectException(NotFoundError::class);

        $this->client->hosting->get('site-missing');
    }

    public function testThrowsWhenSiteIdIsEmptyOnDelete(): void
    {
        try {
            $this->client->hosting->delete('');
            $this->fail('Expected an InvalidArgumentException');
        } catch (InvalidArgumentException $err) {
            $this->assertSame('siteId is required', $err->getMessage());
        }

        $this->assertSame(0, $this->http->callCount());
    }

    public function testDeletesASite(): void
    {
        $this->http->queue(new HttpResponse(200, '{"success":true,"data":{}}'));

        $result = $this->client->hosting->delete('site-1');

        $this->assertSame(['success' => true, 'data' => []], $result);
        $this->assertSame('DELETE', $this->http->requests[0]['method']);
        $this->assertSame(
            'https://api.test.dev/v1/projects/proj-1/hosting/shared/site-1',
            $this->http->requests[0]['url'],
        );
        $this->assertNull($this->http->requests[0]['body']);
    }

    public function testDeletesASiteInAnotherProject(): void
    {
        $this->http->queue(new HttpResponse(200, '{"success":true,"data":{}}'));

        $this->client->hosting->delete('site-1', 'proj-2');

        $this->assertSame(
            'https://api.test.dev/v1/projects/proj-2/hosting/shared/site-1',
            $this->http->requests[0]['url'],
        );
    }

    /** @return array<string, mixed> */
    private function previewFixture(): array
    {
        return [
            'subtotal' => 1500,
            'tax' => 375,
            'creditApplied' => 0,
            'dueToday' => 1875,
            'monthly' => 1500,
            'currency' => 'USD',
            'nextBillingDate' => '2026-11-01T00:00:00.000Z',
        ];
    }

    public function testListsTierPrices(): void
    {
        $prices = [['tier' => 'shared-xs', 'monthly' => 500, 'currency' => 'USD']];
        $this->http->queueJson(200, ['success' => true, 'data' => $prices]);

        $result = $this->client->hosting->prices();

        $this->assertSame(['success' => true, 'data' => $prices], $result);
        $this->assertSame('GET', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE . '/prices', $this->http->requests[0]['url']);
        $this->assertNull($this->http->requests[0]['body']);
    }

    public function testListsTierPricesInAnotherProject(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => []]);

        $this->client->hosting->prices('proj-2');

        $this->assertSame(
            'https://api.test.dev/v1/projects/proj-2/hosting/shared/prices',
            $this->http->requests[0]['url'],
        );
    }

    public function testPreviewsATierWithNoExtraStorageByDefault(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => $this->previewFixture()]);

        $result = $this->client->hosting->preview(['tier' => 'shared-xs']);

        $this->assertSame(['success' => true, 'data' => $this->previewFixture()], $result);
        $this->assertSame('GET', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE . '/preview?tier=shared-xs&extraStorageGb=0', $this->http->requests[0]['url']);
        $this->assertNull($this->http->requests[0]['body']);
    }

    public function testPreviewsExtraStorageInAnotherProject(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => $this->previewFixture()]);

        $this->client->hosting->preview(['tier' => 'shared-s', 'extraStorageGb' => 10], 'proj-2');

        $this->assertSame(
            'https://api.test.dev/v1/projects/proj-2/hosting/shared/preview?tier=shared-s&extraStorageGb=10',
            $this->http->requests[0]['url'],
        );
    }

    public function testRejectsAPreviewWithoutATierWithoutSendingARequest(): void
    {
        try {
            $this->client->hosting->preview(['tier' => '']);
            $this->fail('Expected an InvalidArgumentException');
        } catch (InvalidArgumentException $err) {
            $this->assertSame('tier is required', $err->getMessage());
        }

        $this->assertSame(0, $this->http->callCount());
    }

    public function testCreatesASiteWithOnlyItsName(): void
    {
        $created = ['tenantId' => 'site-1', 'status' => 'ACTIVE'];
        $this->http->queueJson(201, ['success' => true, 'data' => $created]);

        $result = $this->client->hosting->create(['siteName' => 'blog']);

        $this->assertSame(['success' => true, 'data' => $created], $result);
        $this->assertSame('POST', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE, $this->http->requests[0]['url']);
        $this->assertSame('{"siteName":"blog"}', $this->http->requests[0]['body']);
    }

    public function testCreatesASiteWithADatabaseInAnotherProject(): void
    {
        $created = [
            'tenantId' => 'site-1',
            'status' => 'ACTIVE',
            'database' => ['id' => 'db-1', 'name' => 'wp', 'status' => 'ACTIVE'],
        ];
        $this->http->queueJson(201, ['success' => true, 'data' => $created]);

        $result = $this->client->hosting->create([
            'siteName' => 'blog',
            'tier' => 'shared-s',
            'phpVersion' => '8.3',
            'database' => 'wp',
            'extraStorageGb' => 5,
        ], 'proj-2');

        $this->assertSame(['success' => true, 'data' => $created], $result);
        $this->assertSame('https://api.test.dev/v1/projects/proj-2/hosting/shared', $this->http->requests[0]['url']);
        $this->assertSame(
            '{"siteName":"blog","tier":"shared-s","phpVersion":"8.3","database":{"name":"wp"},"extraStorageGb":5}',
            $this->http->requests[0]['body'],
        );
    }

    public function testPreviewsAndCreatesASitePaidByTheYear(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => $this->previewFixture()]);
        $this->http->queueJson(201, ['success' => true, 'data' => ['tenantId' => 'site-1', 'status' => 'ACTIVE']]);

        $this->client->hosting->preview(['tier' => 'STARTER', 'billingInterval' => 'YEAR']);
        $this->client->hosting->create(['siteName' => 'blog', 'billingInterval' => 'YEAR']);

        $this->assertSame(
            self::BASE . '/preview?tier=STARTER&extraStorageGb=0&billingInterval=YEAR',
            $this->http->requests[0]['url'],
        );
        $this->assertSame('{"siteName":"blog","billingInterval":"YEAR"}', $this->http->requests[1]['body']);
    }

    public function testTurnsAYearlySitesRenewalOff(): void
    {
        $renewal = ['paidUntil' => '2027-12-08T00:00:00.000Z', 'renewalCancelledAt' => '2026-12-08T10:00:00.000Z'];
        $this->http->queueJson(200, ['success' => true, 'data' => $renewal]);

        $result = $this->client->hosting->setRenewal('site-1', false);

        $this->assertSame(['success' => true, 'data' => $renewal], $result);
        $this->assertSame('PATCH', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE . '/site-1/renewal', $this->http->requests[0]['url']);
        $this->assertSame('{"renew":false}', $this->http->requests[0]['body']);
    }

    public function testRejectsARenewalWithoutASiteWithoutSendingARequest(): void
    {
        try {
            $this->client->hosting->setRenewal('', true);
            $this->fail('Expected an InvalidArgumentException');
        } catch (InvalidArgumentException $err) {
            $this->assertSame('siteId is required', $err->getMessage());
        }

        $this->assertSame(0, $this->http->callCount());
    }

    public function testRejectsACreateWithoutASiteNameWithoutSendingARequest(): void
    {
        try {
            $this->client->hosting->create(['siteName' => '', 'tier' => 'shared-xs']);
            $this->fail('Expected an InvalidArgumentException');
        } catch (InvalidArgumentException $err) {
            $this->assertSame('siteName is required', $err->getMessage());
        }

        $this->assertSame(0, $this->http->callCount());
    }

    /** @return array<string, mixed> */
    private function imageFixture(): array
    {
        return [
            'current' => ['phpVersion' => '8.4', 'tag' => '8.4-20261001', 'digest' => 'sha256:' . str_repeat('a', 64)],
            'updatedAt' => '2026-10-01T03:00:00.000Z',
            'update' => [
                'phpVersion' => '8.4',
                'tag' => '8.4-20261025',
                'digest' => 'sha256:' . str_repeat('b', 64),
                'builtAt' => '2026-10-25T02:00:00.000Z',
                'critical' => true,
                'knownExploited' => false,
                'cves' => ['CVE-2026-0001'],
                'phpPatch' => '8.4.28',
                'phpRelease' => true,
            ],
            'forcedUpdate' => ['deadline' => '2026-10-30T00:00:00.000Z'],
            'rollback' => [
                'phpVersion' => '8.3',
                'tag' => '8.3-20260901',
                'digest' => 'sha256:' . str_repeat('c', 64),
                'until' => '2026-10-08T03:00:00.000Z',
            ],
            'php' => [
                'version' => '8.4',
                'securitySupportEnds' => '2028-12-31',
                'deprecated' => false,
                'offered' => ['8.3', '8.4'],
            ],
        ];
    }

    /** @return array<string, mixed> */
    private function mailFixture(): array
    {
        return [
            'available' => true,
            'enabled' => true,
            'fromAddress' => 'wordpress@example.com',
            'credentialId' => 'cred-1',
            'emailDomainId' => 'ed-1',
            'domains' => [['id' => 'ed-1', 'name' => 'example.com']],
        ];
    }

    public function testReadsTheImageStatus(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => $this->imageFixture()]);

        $result = $this->client->hosting->image('site-1');

        $this->assertSame(['success' => true, 'data' => $this->imageFixture()], $result);
        $this->assertSame('GET', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE . '/site-1/image', $this->http->requests[0]['url']);
    }

    public function testUpdatesTheImageWithNoBody(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => $this->imageFixture()]);

        $this->client->hosting->updateImage('site-1');

        $this->assertSame('POST', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE . '/site-1/image/update', $this->http->requests[0]['url']);
        $this->assertNull($this->http->requests[0]['body']);
    }

    public function testRollsBackTheImageInAnotherProject(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => $this->imageFixture()]);

        $this->client->hosting->rollbackImage('site-1', 'proj-2');

        $this->assertSame('POST', $this->http->requests[0]['method']);
        $this->assertSame(
            'https://api.test.dev/v1/projects/proj-2/hosting/shared/site-1/image/rollback',
            $this->http->requests[0]['url'],
        );
    }

    public function testSendsAnyPhpVersionAndLeavesTheOfferToTheApi(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => $this->imageFixture()]);

        $this->client->hosting->setPhpVersion('site-1', '9.0');

        $this->assertSame('PATCH', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE . '/site-1/php-version', $this->http->requests[0]['url']);
        $this->assertSame('{"phpVersion":"9.0"}', $this->http->requests[0]['body']);
    }

    public function testRejectsAnEmptyPhpVersionWithoutSendingARequest(): void
    {
        try {
            $this->client->hosting->setPhpVersion('site-1', '');
            $this->fail('Expected an InvalidArgumentException');
        } catch (InvalidArgumentException $err) {
            $this->assertSame('phpVersion is required', $err->getMessage());
        }

        $this->assertSame(0, $this->http->callCount());
    }

    public function testReadsTheMailStatus(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => $this->mailFixture()]);

        $result = $this->client->hosting->mail('site-1');

        $this->assertSame(['success' => true, 'data' => $this->mailFixture()], $result);
        $this->assertSame('GET', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE . '/site-1/mail', $this->http->requests[0]['url']);
    }

    public function testEnablesMailWithTheDomainAndLocalPart(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => $this->mailFixture()]);

        $this->client->hosting->enableMail('site-1', ['emailDomainId' => 'ed-1', 'localPart' => 'wordpress']);

        $this->assertSame('PUT', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE . '/site-1/mail', $this->http->requests[0]['url']);
        $this->assertSame('{"emailDomainId":"ed-1","localPart":"wordpress"}', $this->http->requests[0]['body']);
    }

    public function testDisablesMail(): void
    {
        $off = [
            ...$this->mailFixture(),
            'enabled' => false,
            'fromAddress' => null,
            'credentialId' => null,
            'emailDomainId' => null,
        ];
        $this->http->queueJson(200, ['success' => true, 'data' => $off]);

        $result = $this->client->hosting->disableMail('site-1', 'proj-2');

        $this->assertFalse($result['data']['enabled']);
        $this->assertSame('DELETE', $this->http->requests[0]['method']);
        $this->assertSame(
            'https://api.test.dev/v1/projects/proj-2/hosting/shared/site-1/mail',
            $this->http->requests[0]['url'],
        );
    }

    public function testRejectsAnEmptySiteIdOnImageAndMailWithoutSendingARequest(): void
    {
        $calls = [
            'image' => fn () => $this->client->hosting->image(''),
            'updateImage' => fn () => $this->client->hosting->updateImage(''),
            'rollbackImage' => fn () => $this->client->hosting->rollbackImage(''),
            'setPhpVersion' => fn () => $this->client->hosting->setPhpVersion('', '8.4'),
            'mail' => fn () => $this->client->hosting->mail(''),
            'enableMail' => fn () => $this->client->hosting->enableMail(
                '',
                ['emailDomainId' => 'ed-1', 'localPart' => 'wp'],
            ),
            'disableMail' => fn () => $this->client->hosting->disableMail(''),
        ];

        foreach ($calls as $method => $call) {
            try {
                $call();
                $this->fail("Expected an InvalidArgumentException from {$method}");
            } catch (InvalidArgumentException $err) {
                $this->assertSame('siteId is required', $err->getMessage());
            }
        }

        $this->assertSame(0, $this->http->callCount());
    }

    public function testRejectsInvalidEnableMailInputWithoutSendingARequest(): void
    {
        $valid = ['emailDomainId' => 'ed-1', 'localPart' => 'wordpress'];
        $cases = [
            'emailDomainId is required' => fn () => $this->client->hosting->enableMail(
                'site-1',
                ['emailDomainId' => '', 'localPart' => 'wordpress'],
            ),
            'localPart is required' => fn () => $this->client->hosting->enableMail(
                'site-1',
                ['emailDomainId' => 'ed-1', 'localPart' => ''],
            ),
            'Unknown field "local_part"' => fn () => $this->client->hosting->enableMail(
                'site-1',
                [...$valid, 'local_part' => 'wordpress'],
            ),
        ];

        foreach ($cases as $message => $call) {
            try {
                $call();
                $this->fail('Expected an InvalidArgumentException');
            } catch (InvalidArgumentException $err) {
                $this->assertSame($message, $err->getMessage());
            }
        }

        $this->assertSame(0, $this->http->callCount());
    }

    public function testListsASitesDomains(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => []]);

        $this->client->hosting->domains('site-1');

        $this->assertSame('GET', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE . '/site-1/domains', $this->http->requests[0]['url']);
    }

    public function testAttachesADomainWithOnlyTheBehaviourGiven(): void
    {
        $attached = [
            'domainId' => 'dom-2',
            'hostname' => 'shop.example.com',
            'dnsRecordsCreated' => true,
            'instructions' => [
                'recordType' => 'CNAME',
                'name' => 'shop.example.com',
                'value' => 'sites.cosmoner.com',
                'ownershipVerification' => null,
                'status' => 'pending',
            ],
        ];
        $this->http->queueJson(201, ['success' => true, 'data' => $attached]);

        $result = $this->client->hosting->attachDomain(
            'site-1',
            ['hostname' => 'shop.example.com', 'path' => 'example.com/shop'],
        );

        $this->assertTrue($result['data']['dnsRecordsCreated']);
        $this->assertSame('POST', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE . '/site-1/domains', $this->http->requests[0]['url']);
        $this->assertSame(
            '{"hostname":"shop.example.com","path":"example.com\\/shop"}',
            $this->http->requests[0]['body'],
        );
    }

    public function testUpdatesTheWholeBehaviourAWebsiteByDefault(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => []]);
        $this->http->queueJson(200, ['success' => true, 'data' => []]);

        $this->client->hosting->updateDomain(
            'site-1',
            'dom-1',
            ['kind' => 'REDIRECT', 'redirectTarget' => 'https://example.com', 'redirectStatus' => 302],
        );
        $this->client->hosting->updateDomain('site-1', 'dom-1');

        $this->assertSame('PATCH', $this->http->requests[0]['method']);
        $this->assertSame(self::BASE . '/site-1/domains/dom-1', $this->http->requests[0]['url']);
        $this->assertSame(
            ['kind' => 'REDIRECT', 'redirectTarget' => 'https://example.com', 'redirectStatus' => 302],
            json_decode((string) $this->http->requests[0]['body'], true),
        );
        $this->assertSame(['kind' => 'SITE'], json_decode((string) $this->http->requests[1]['body'], true));
    }

    public function testDetachesADomain(): void
    {
        $this->http->queueJson(200, ['success' => true, 'data' => []]);

        $this->client->hosting->detachDomain('site-1', 'dom-1', 'proj-2');

        $this->assertSame('DELETE', $this->http->requests[0]['method']);
        $this->assertSame(
            'https://api.test.dev/v1/projects/proj-2/hosting/shared/site-1/domains/dom-1',
            $this->http->requests[0]['url'],
        );
    }

    public function testRejectsInvalidDomainInputWithoutSendingARequest(): void
    {
        $cases = [
            'siteId is required' => fn () => $this->client->hosting->domains(''),
            'hostname is required' => fn () => $this->client->hosting->attachDomain('site-1', ['hostname' => '']),
            'domainId is required' => fn () => $this->client->hosting->detachDomain('site-1', ''),
            'Unknown field "redirect_target"' => fn () => $this->client->hosting->updateDomain(
                'site-1',
                'dom-1',
                ['redirect_target' => 'https://example.com'],
            ),
        ];

        foreach ($cases as $message => $call) {
            try {
                $call();
                $this->fail("Expected an InvalidArgumentException: {$message}");
            } catch (InvalidArgumentException $err) {
                $this->assertSame($message, $err->getMessage());
            }
        }

        $this->assertSame(0, $this->http->callCount());
    }
}
