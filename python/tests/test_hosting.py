import json

import pytest

from cosmoner import AsyncCosmoner, Cosmoner, NotFoundError

BASE = "https://api.test.dev/v1/projects/proj-1/hosting/shared"

PREVIEW = {
    "subtotal": 1000,
    "tax": None,
    "creditApplied": 0,
    "dueToday": 1000,
    "monthly": 1000,
    "currency": "USD",
    "nextBillingDate": "2026-11-01T00:00:00.000Z",
}

SITE = {
    "id": "site-1",
    "siteName": "blog",
    "phpVersion": "8.3",
    "unixUser": "u_blog",
    "documentRoot": "/var/www/u_blog/blog.cosmoner.com/public_html",
    "internalHostname": "blog.cosmoner.com",
    "url": "https://blog.cosmoner.com",
    "tier": "shared-xs",
    "sshEnabled": False,
    "status": "ACTIVE",
    "sftpHost": "sftp.cosmoner.com",
    "sftpPort": 2222,
    "createdAt": "2026-09-01T12:00:00.000Z",
}

ACCESS = {
    "username": "u_blog",
    "host": "sftp.cosmoner.com",
    "sftp": {"port": 2222},
    "ssh": {"port": 2222, "enabled": False},
}


@pytest.fixture()
def client():
    """Provide a Cosmoner client configured for testing, with retries disabled."""
    return Cosmoner(
        api_key="key-123",
        project_id="proj-1",
        base_url="https://api.test.dev",
        max_retries=0,
    )


class TestHostingValidation:
    """Tests for client-side argument validation."""

    def test_requires_a_site_id_on_get(self, client):
        with pytest.raises(ValueError, match="site_id is required"):
            client.hosting.get("")

    def test_requires_a_site_id_on_access(self, client):
        with pytest.raises(ValueError, match="site_id is required"):
            client.hosting.access("")

    def test_requires_a_project_id_when_the_client_has_no_default(self):
        scopeless = Cosmoner(api_key="key-123", max_retries=0)

        with pytest.raises(ValueError, match="project_id is required"):
            scopeless.hosting.list()


class TestHosting:
    """Tests for hosting site reads via mocked HTTP."""

    def test_lists_sites(self, client, httpx_mock):
        httpx_mock.add_response(url=BASE, json={"success": True, "data": [SITE]})

        result = client.hosting.list()

        assert result["data"] == [SITE]
        assert httpx_mock.get_request().method == "GET"

    def test_fetches_a_site_without_a_query_string_by_default(self, client, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/site-1", json={"success": True, "data": {**SITE, "ready": True}}
        )

        result = client.hosting.get("site-1")

        assert result["data"]["ready"] is True
        assert httpx_mock.get_request().url.query == b""

    def test_asks_for_credentials_when_requested(self, client, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/site-1?credentials=true",
            json={
                "success": True,
                "data": {**SITE, "ready": True, "sftpPassword": "s3cret"},
            },
        )

        result = client.hosting.get("site-1", credentials=True)

        assert result["data"]["sftpPassword"] == "s3cret"

    def test_fetches_access_details(self, client, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/site-1/access", json={"success": True, "data": ACCESS}
        )

        result = client.hosting.access("site-1")

        assert result["data"] == ACCESS

    def test_targets_another_project_per_call(self, client, httpx_mock):
        httpx_mock.add_response(
            url="https://api.test.dev/v1/projects/proj-2/hosting/shared",
            json={"success": True, "data": []},
        )

        client.hosting.list(project_id="proj-2")

        assert "proj-2" in str(httpx_mock.get_request().url)

    def test_maps_a_404_onto_not_found_error(self, client, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/site-missing",
            status_code=404,
            json={
                "success": False,
                "error": {"code": "NOT_FOUND", "message": "Site not found"},
            },
        )

        with pytest.raises(NotFoundError):
            client.hosting.get("site-missing")


class TestAsyncHosting:
    """Tests for the async hosting namespace."""

    async def test_lists_sites(self, httpx_mock):
        httpx_mock.add_response(url=BASE, json={"success": True, "data": [SITE]})

        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            result = await client.hosting.list()

        assert result["data"] == [SITE]

    async def test_asks_for_credentials_when_requested(self, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/site-1?credentials=true",
            json={"success": True, "data": {**SITE, "sftpPassword": "s3cret"}},
        )

        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            result = await client.hosting.get("site-1", credentials=True)

        assert result["data"]["sftpPassword"] == "s3cret"

    async def test_fetches_access_details(self, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/site-1/access", json={"success": True, "data": ACCESS}
        )

        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            result = await client.hosting.access("site-1")

        assert result["data"] == ACCESS

    async def test_validates_the_site_id_before_any_request(self, httpx_mock):
        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            with pytest.raises(ValueError, match="site_id is required"):
                await client.hosting.get("")


class TestHostingSiteDelete:
    """Tests for deleting a hosting site via mocked HTTP."""

    def test_deletes_hosting_site_returning_the_envelope(self, client, httpx_mock):
        httpx_mock.add_response(url=f"{BASE}/site-1", json={"success": True, "data": {}})

        assert client.hosting.delete("site-1") == {"success": True, "data": {}}
        assert httpx_mock.get_request().method == "DELETE"

    def test_targets_another_project_per_call(self, client, httpx_mock):
        httpx_mock.add_response(
            url="https://api.test.dev/v1/projects/proj-2/hosting/shared/site-1",
            json={"success": True, "data": {}},
        )

        client.hosting.delete("site-1", project_id="proj-2")

        assert httpx_mock.get_request().method == "DELETE"

    def test_requires_site_id_before_any_request(self, client, httpx_mock):
        with pytest.raises(ValueError, match="site_id is required"):
            client.hosting.delete("")

        assert httpx_mock.get_requests() == []


class TestAsyncHostingSiteDelete:
    """Tests for deleting a hosting site through the async client."""

    async def test_deletes_hosting_site_returning_the_envelope(self, httpx_mock):
        httpx_mock.add_response(url=f"{BASE}/site-1", json={"success": True, "data": {}})

        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            assert await client.hosting.delete("site-1") == {"success": True, "data": {}}

        assert httpx_mock.get_request().method == "DELETE"

    async def test_targets_another_project_per_call(self, httpx_mock):
        httpx_mock.add_response(
            url="https://api.test.dev/v1/projects/proj-2/hosting/shared/site-1",
            json={"success": True, "data": {}},
        )

        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            await client.hosting.delete("site-1", project_id="proj-2")

        assert httpx_mock.get_request().method == "DELETE"

    async def test_requires_site_id_before_any_request(self, httpx_mock):
        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            with pytest.raises(ValueError, match="site_id is required"):
                await client.hosting.delete("")

        assert httpx_mock.get_requests() == []


class TestHostingPrices:
    """Tests for reading tier prices and pricing a site before creating it."""

    def test_lists_tier_prices(self, client, httpx_mock):
        envelope = {
            "success": True,
            "data": [{"tier": "shared-xs", "monthly": 500, "currency": "USD"}],
        }
        httpx_mock.add_response(url=f"{BASE}/prices", json=envelope)

        assert client.hosting.prices() == envelope
        assert httpx_mock.get_request().method == "GET"

    def test_previews_with_no_extra_storage_by_default(self, client, httpx_mock):
        envelope = {"success": True, "data": PREVIEW}
        httpx_mock.add_response(
            url=f"{BASE}/preview?tier=shared-xs&extraStorageGb=0", json=envelope
        )

        result = client.hosting.preview(tier="shared-xs")

        assert result == envelope
        assert httpx_mock.get_request().url.query == b"tier=shared-xs&extraStorageGb=0"

    def test_previews_extra_storage_in_another_project(self, client, httpx_mock):
        httpx_mock.add_response(
            url=(
                "https://api.test.dev/v1/projects/proj-2/hosting/shared/preview"
                "?tier=shared-s&extraStorageGb=10"
            ),
            json={"success": True, "data": PREVIEW},
        )

        client.hosting.preview(tier="shared-s", extra_storage_gb=10, project_id="proj-2")

        assert httpx_mock.get_request().url.query == b"tier=shared-s&extraStorageGb=10"

    def test_requires_a_tier_before_any_request(self, client, httpx_mock):
        with pytest.raises(ValueError, match="tier is required"):
            client.hosting.preview(tier="")

        assert httpx_mock.get_requests() == []


class TestHostingCreate:
    """Tests for creating a hosting site via mocked HTTP."""

    def test_sends_only_the_site_name(self, client, httpx_mock):
        envelope = {"success": True, "data": {"tenantId": "site-1", "status": "PENDING"}}
        httpx_mock.add_response(url=BASE, method="POST", status_code=201, json=envelope)

        result = client.hosting.create(site_name="blog")

        assert result == envelope
        request = httpx_mock.get_request()
        assert request.method == "POST"
        assert json.loads(request.content) == {"siteName": "blog"}

    def test_sends_the_optional_fields_and_wraps_the_database(self, client, httpx_mock):
        httpx_mock.add_response(
            url="https://api.test.dev/v1/projects/proj-2/hosting/shared",
            method="POST",
            status_code=201,
            json={"success": True, "data": {"tenantId": "site-1", "status": "PENDING"}},
        )

        client.hosting.create(
            site_name="blog",
            tier="shared-s",
            php_version="8.3",
            database="wordpress",
            extra_storage_gb=5,
            project_id="proj-2",
        )

        assert json.loads(httpx_mock.get_request().content) == {
            "siteName": "blog",
            "tier": "shared-s",
            "phpVersion": "8.3",
            "database": {"name": "wordpress"},
            "extraStorageGb": 5,
        }

    def test_requires_a_site_name_before_any_request(self, client, httpx_mock):
        with pytest.raises(ValueError, match="site_name is required"):
            client.hosting.create(site_name="")

        assert httpx_mock.get_requests() == []


class TestHostingYearly:
    """Tests for paying a site by the year and its renewal."""

    def test_previews_and_creates_a_year(self, client, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/preview?tier=STARTER&extraStorageGb=0&billingInterval=YEAR",
            json={"success": True, "data": {**PREVIEW, "yearly": 3000}},
        )
        httpx_mock.add_response(
            url=BASE,
            method="POST",
            status_code=201,
            json={"success": True, "data": {"tenantId": "site-1", "status": "PENDING"}},
        )

        quote = client.hosting.preview(tier="STARTER", billing_interval="YEAR")
        client.hosting.create(site_name="blog", billing_interval="YEAR")

        assert quote["data"]["yearly"] == 3000
        create = httpx_mock.get_requests()[1]
        assert json.loads(create.content) == {
            "siteName": "blog",
            "billingInterval": "YEAR",
        }

    def test_turns_renewal_off(self, client, httpx_mock):
        renewal = {"paidUntil": "2027-12-08T00:00:00.000Z", "renewalCancelledAt": None}
        httpx_mock.add_response(
            url=f"{BASE}/site-1/renewal",
            method="PATCH",
            json={"success": True, "data": renewal},
        )

        result = client.hosting.set_renewal("site-1", renew=False)

        assert result["data"] == renewal
        assert json.loads(httpx_mock.get_request().content) == {"renew": False}

    def test_requires_a_site_and_a_bool_before_any_request(self, client, httpx_mock):
        with pytest.raises(ValueError, match="site_id is required"):
            client.hosting.set_renewal("", renew=True)
        with pytest.raises(ValueError, match="True or False"):
            client.hosting.set_renewal("site-1", renew="no")  # type: ignore[arg-type]

        assert httpx_mock.get_requests() == []

    async def test_async_turns_renewal_back_on(self, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/site-1/renewal",
            method="PATCH",
            json={
                "success": True,
                "data": {"paidUntil": None, "renewalCancelledAt": None},
            },
        )

        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            await client.hosting.set_renewal("site-1", renew=True)

        assert json.loads(httpx_mock.get_request().content) == {"renew": True}


class TestAsyncHostingCreate:
    """Tests for pricing and creating a hosting site through the async client."""

    async def test_lists_prices_and_previews(self, httpx_mock):
        prices = [{"tier": "shared-xs", "monthly": 500, "currency": "USD"}]
        httpx_mock.add_response(
            url=f"{BASE}/prices", json={"success": True, "data": prices}
        )
        httpx_mock.add_response(
            url=f"{BASE}/preview?tier=shared-xs&extraStorageGb=0",
            json={"success": True, "data": PREVIEW},
        )

        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            assert (await client.hosting.prices())["data"] == prices
            assert (await client.hosting.preview(tier="shared-xs"))["data"] == PREVIEW

    async def test_creates_a_site(self, httpx_mock):
        envelope = {"success": True, "data": {"tenantId": "site-1", "status": "PENDING"}}
        httpx_mock.add_response(url=BASE, method="POST", status_code=201, json=envelope)

        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            result = await client.hosting.create(site_name="blog", database="wp")

        assert result == envelope
        assert json.loads(httpx_mock.get_request().content) == {
            "siteName": "blog",
            "database": {"name": "wp"},
        }

    async def test_requires_a_site_name_before_any_request(self, httpx_mock):
        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            with pytest.raises(ValueError, match="site_name is required"):
                await client.hosting.create(site_name="")
            with pytest.raises(ValueError, match="tier is required"):
                await client.hosting.preview(tier="")

        assert httpx_mock.get_requests() == []


IMAGE = {
    "current": {
        "phpVersion": "8.4",
        "tag": "8.4-20261001",
        "digest": "sha256:" + "a" * 64,
    },
    "updatedAt": "2026-10-01T03:00:00.000Z",
    "update": {
        "phpVersion": "8.4",
        "tag": "8.4-20261025",
        "digest": "sha256:" + "b" * 64,
        "builtAt": "2026-10-25T02:00:00.000Z",
        "critical": True,
        "knownExploited": False,
        "cves": ["CVE-2026-0001"],
        "phpPatch": "8.4.28",
        "phpRelease": True,
    },
    "forcedUpdate": {"deadline": "2026-10-30T00:00:00.000Z"},
    "rollback": {
        "phpVersion": "8.3",
        "tag": "8.3-20260901",
        "digest": "sha256:" + "c" * 64,
        "until": "2026-10-08T03:00:00.000Z",
    },
    "php": {
        "version": "8.4",
        "securitySupportEnds": "2028-12-31",
        "deprecated": False,
        "offered": ["8.3", "8.4"],
    },
}

MAIL = {
    "available": True,
    "enabled": True,
    "fromAddress": "wordpress@example.com",
    "credentialId": "cred-1",
    "emailDomainId": "ed-1",
    "domains": [{"id": "ed-1", "name": "example.com"}],
}


class TestHostingImage:
    """Tests for the site image and PHP version routes via mocked HTTP."""

    def test_reads_the_image_status(self, client, httpx_mock):
        envelope = {"success": True, "data": IMAGE}
        httpx_mock.add_response(url=f"{BASE}/site-1/image", json=envelope)

        assert client.hosting.image("site-1") == envelope
        assert httpx_mock.get_request().method == "GET"

    def test_updates_the_image_with_no_body(self, client, httpx_mock):
        envelope = {
            "success": True,
            "data": {**IMAGE, "update": None, "forcedUpdate": None},
        }
        httpx_mock.add_response(
            url=f"{BASE}/site-1/image/update", method="POST", json=envelope
        )

        assert client.hosting.update_image("site-1") == envelope
        assert httpx_mock.get_request().content == b""

    def test_rolls_back_in_another_project(self, client, httpx_mock):
        httpx_mock.add_response(
            url="https://api.test.dev/v1/projects/proj-2/hosting/shared/site-1/image/rollback",
            method="POST",
            json={"success": True, "data": {**IMAGE, "rollback": None}},
        )

        client.hosting.rollback_image("site-1", project_id="proj-2")

        assert httpx_mock.get_request().method == "POST"

    def test_sends_any_php_version_and_leaves_the_offer_to_the_api(
        self, client, httpx_mock
    ):
        httpx_mock.add_response(
            url=f"{BASE}/site-1/php-version",
            method="PATCH",
            json={"success": True, "data": IMAGE},
        )

        client.hosting.set_php_version("site-1", php_version="9.0")

        assert json.loads(httpx_mock.get_request().content) == {"phpVersion": "9.0"}

    def test_requires_a_site_id_and_version_before_any_request(self, client, httpx_mock):
        with pytest.raises(ValueError, match="site_id is required"):
            client.hosting.image("")
        with pytest.raises(ValueError, match="site_id is required"):
            client.hosting.update_image("")
        with pytest.raises(ValueError, match="site_id is required"):
            client.hosting.rollback_image("")
        with pytest.raises(ValueError, match="site_id is required"):
            client.hosting.set_php_version("", php_version="8.4")
        with pytest.raises(ValueError, match="php_version is required"):
            client.hosting.set_php_version("site-1", php_version="")

        assert httpx_mock.get_requests() == []


class TestHostingMail:
    """Tests for a site's email routes via mocked HTTP."""

    def test_reads_the_mail_status(self, client, httpx_mock):
        envelope = {"success": True, "data": MAIL}
        httpx_mock.add_response(url=f"{BASE}/site-1/mail", json=envelope)

        assert client.hosting.mail("site-1") == envelope

    def test_enables_mail_with_the_domain_and_local_part(self, client, httpx_mock):
        envelope = {"success": True, "data": MAIL}
        httpx_mock.add_response(url=f"{BASE}/site-1/mail", method="PUT", json=envelope)

        result = client.hosting.enable_mail(
            "site-1", email_domain_id="ed-1", local_part="wordpress"
        )

        assert result == envelope
        assert json.loads(httpx_mock.get_request().content) == {
            "emailDomainId": "ed-1",
            "localPart": "wordpress",
        }

    def test_disables_mail(self, client, httpx_mock):
        off = {**MAIL, "enabled": False, "fromAddress": None, "credentialId": None}
        httpx_mock.add_response(
            url=f"{BASE}/site-1/mail",
            method="DELETE",
            json={"success": True, "data": off},
        )

        assert client.hosting.disable_mail("site-1")["data"]["enabled"] is False

    def test_requires_its_arguments_before_any_request(self, client, httpx_mock):
        with pytest.raises(ValueError, match="site_id is required"):
            client.hosting.mail("")
        with pytest.raises(ValueError, match="site_id is required"):
            client.hosting.disable_mail("")
        with pytest.raises(ValueError, match="site_id is required"):
            client.hosting.enable_mail("", email_domain_id="ed-1", local_part="wp")
        with pytest.raises(ValueError, match="email_domain_id is required"):
            client.hosting.enable_mail("site-1", email_domain_id="", local_part="wp")
        with pytest.raises(ValueError, match="local_part is required"):
            client.hosting.enable_mail("site-1", email_domain_id="ed-1", local_part="")

        assert httpx_mock.get_requests() == []


class TestAsyncHostingImageAndMail:
    """Tests for the image, PHP version and mail routes through the async client."""

    async def test_image_routes(self, httpx_mock):
        envelope = {"success": True, "data": IMAGE}
        httpx_mock.add_response(url=f"{BASE}/site-1/image", json=envelope)
        httpx_mock.add_response(
            url=f"{BASE}/site-1/image/update", method="POST", json=envelope
        )
        httpx_mock.add_response(
            url=f"{BASE}/site-1/image/rollback", method="POST", json=envelope
        )
        httpx_mock.add_response(
            url=f"{BASE}/site-1/php-version", method="PATCH", json=envelope
        )

        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            assert await client.hosting.image("site-1") == envelope
            assert await client.hosting.update_image("site-1") == envelope
            assert await client.hosting.rollback_image("site-1") == envelope
            assert (
                await client.hosting.set_php_version("site-1", php_version="8.3")
                == envelope
            )

        requests = httpx_mock.get_requests()
        assert [r.method for r in requests] == ["GET", "POST", "POST", "PATCH"]
        assert json.loads(requests[3].content) == {"phpVersion": "8.3"}

    async def test_mail_routes(self, httpx_mock):
        envelope = {"success": True, "data": MAIL}
        httpx_mock.add_response(url=f"{BASE}/site-1/mail", method="GET", json=envelope)
        httpx_mock.add_response(url=f"{BASE}/site-1/mail", method="PUT", json=envelope)
        httpx_mock.add_response(url=f"{BASE}/site-1/mail", method="DELETE", json=envelope)

        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            assert await client.hosting.mail("site-1") == envelope
            assert (
                await client.hosting.enable_mail(
                    "site-1", email_domain_id="ed-1", local_part="wordpress"
                )
                == envelope
            )
            assert await client.hosting.disable_mail("site-1") == envelope

        requests = httpx_mock.get_requests()
        assert [r.method for r in requests] == ["GET", "PUT", "DELETE"]
        assert json.loads(requests[1].content) == {
            "emailDomainId": "ed-1",
            "localPart": "wordpress",
        }

    async def test_validates_before_any_request(self, httpx_mock):
        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            with pytest.raises(ValueError, match="site_id is required"):
                await client.hosting.image("")
            with pytest.raises(ValueError, match="php_version is required"):
                await client.hosting.set_php_version("site-1", php_version="")
            with pytest.raises(ValueError, match="local_part is required"):
                await client.hosting.enable_mail(
                    "site-1", email_domain_id="ed-1", local_part=""
                )
            with pytest.raises(ValueError, match="site_id is required"):
                await client.hosting.disable_mail("")

        assert httpx_mock.get_requests() == []


ATTACHED = {
    "domainId": "dom-2",
    "hostname": "shop.example.com",
    "dnsRecordsCreated": True,
    "instructions": {
        "recordType": "CNAME",
        "name": "shop.example.com",
        "value": "sites.cosmoner.com",
        "ownershipVerification": None,
        "status": "pending",
    },
}


class TestHostingDomains:
    """Tests for a site's domain routes via mocked HTTP."""

    def test_lists_the_domains(self, client, httpx_mock):
        envelope = {"success": True, "data": [{"id": "dom-1", "hostname": "example.com"}]}
        httpx_mock.add_response(url=f"{BASE}/site-1/domains", json=envelope)

        assert client.hosting.domains("site-1") == envelope

    def test_attaches_with_only_the_behaviour_given(self, client, httpx_mock):
        envelope = {"success": True, "data": ATTACHED}
        httpx_mock.add_response(
            url=f"{BASE}/site-1/domains", method="POST", status_code=201, json=envelope
        )

        result = client.hosting.attach_domain(
            "site-1", hostname="shop.example.com", path="example.com/shop"
        )

        assert result["data"]["dnsRecordsCreated"] is True
        assert json.loads(httpx_mock.get_request().content) == {
            "hostname": "shop.example.com",
            "path": "example.com/shop",
        }

    def test_updates_the_whole_behaviour_a_website_by_default(self, client, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/site-1/domains/dom-1",
            method="PATCH",
            json={"success": True, "data": {}},
            is_reusable=True,
        )

        client.hosting.update_domain(
            "site-1",
            "dom-1",
            kind="REDIRECT",
            redirect_target="https://example.com",
            redirect_status=302,
        )
        client.hosting.update_domain("site-1", "dom-1")

        bodies = [json.loads(r.content) for r in httpx_mock.get_requests()]
        assert bodies == [
            {
                "kind": "REDIRECT",
                "redirectTarget": "https://example.com",
                "redirectStatus": 302,
            },
            {"kind": "SITE"},
        ]

    def test_detaches(self, client, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/site-1/domains/dom-1",
            method="DELETE",
            json={"success": True, "data": {}},
        )

        assert client.hosting.detach_domain("site-1", "dom-1") == {
            "success": True,
            "data": {},
        }

    def test_requires_its_arguments_before_any_request(self, client, httpx_mock):
        with pytest.raises(ValueError, match="site_id is required"):
            client.hosting.domains("")
        with pytest.raises(ValueError, match="hostname is required"):
            client.hosting.attach_domain("site-1", hostname="")
        with pytest.raises(ValueError, match="domain_id is required"):
            client.hosting.update_domain("site-1", "")
        with pytest.raises(ValueError, match="domain_id is required"):
            client.hosting.detach_domain("site-1", "")

        assert httpx_mock.get_requests() == []


class TestAsyncHostingDomains:
    """Tests for the domain routes through the async client."""

    async def test_domain_routes(self, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/site-1/domains", method="GET", json={"success": True, "data": []}
        )
        httpx_mock.add_response(
            url=f"{BASE}/site-1/domains",
            method="POST",
            status_code=201,
            json={"success": True, "data": ATTACHED},
        )
        httpx_mock.add_response(
            url=f"{BASE}/site-1/domains/dom-2",
            method="PATCH",
            json={"success": True, "data": {}},
        )
        httpx_mock.add_response(
            url=f"{BASE}/site-1/domains/dom-2",
            method="DELETE",
            json={"success": True, "data": {}},
        )

        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            await client.hosting.domains("site-1")
            attached = await client.hosting.attach_domain(
                "site-1", hostname="shop.example.com", kind="PARKED"
            )
            await client.hosting.update_domain("site-1", "dom-2", path="example.com/shop")
            await client.hosting.detach_domain("site-1", "dom-2")

        assert attached["data"]["domainId"] == "dom-2"
        requests = httpx_mock.get_requests()
        assert [r.method for r in requests] == ["GET", "POST", "PATCH", "DELETE"]
        assert json.loads(requests[1].content) == {
            "hostname": "shop.example.com",
            "kind": "PARKED",
        }
        assert json.loads(requests[2].content) == {
            "kind": "SITE",
            "path": "example.com/shop",
        }

    async def test_validates_before_any_request(self, httpx_mock):
        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            with pytest.raises(ValueError, match="hostname is required"):
                await client.hosting.attach_domain("site-1", hostname="")
            with pytest.raises(ValueError, match="domain_id is required"):
                await client.hosting.detach_domain("site-1", "")

        assert httpx_mock.get_requests() == []
