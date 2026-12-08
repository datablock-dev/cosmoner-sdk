"""Hosting service namespace — shared web hosting sites and what they run.

Covers the sites themselves, how to reach their files, the build of the site image
each one runs, whether its PHP ``mail()`` can send, and the domains it answers on.
"""

from __future__ import annotations

from typing import Any

from ._config import ClientConfig, resolve_project_id
from ._transport import AsyncTransport, Transport


def _require_site_id(site_id: str) -> None:
    """Rejects an empty site id before it becomes a malformed route."""
    if not site_id:
        raise ValueError("site_id is required")


def _credentials_params(credentials: bool) -> dict[str, str] | None:
    """Builds the query that asks for the SFTP password, or none when not wanted."""
    return {"credentials": "true"} if credentials else None


def _preview_params(
    tier: str, extra_storage_gb: int, billing_interval: str | None
) -> dict[str, Any]:
    """Validates preview arguments and shapes them into the query string."""
    if not tier:
        raise ValueError("tier is required")

    params: dict[str, Any] = {"tier": tier, "extraStorageGb": extra_storage_gb}
    if billing_interval is not None:
        params["billingInterval"] = billing_interval
    return params


def _create_payload(
    site_name: str,
    tier: str | None,
    billing_interval: str | None,
    php_version: str | None,
    database: str | None,
    extra_storage_gb: int | None,
) -> dict[str, Any]:
    """Validates create arguments and shapes them into the API request body."""
    if not site_name:
        raise ValueError("site_name is required")

    payload: dict[str, Any] = {"siteName": site_name}
    if tier is not None:
        payload["tier"] = tier
    if billing_interval is not None:
        payload["billingInterval"] = billing_interval
    if php_version is not None:
        payload["phpVersion"] = php_version
    if database is not None:
        payload["database"] = {"name": database}
    if extra_storage_gb is not None:
        payload["extraStorageGb"] = extra_storage_gb

    return payload


def _renewal_payload(renew: bool) -> dict[str, Any]:
    """Rejects anything but a real bool, so a truthy string cannot turn renewal on."""
    if not isinstance(renew, bool):
        raise ValueError("renew must be True or False")

    return {"renew": renew}


def _require_php_version(php_version: str) -> None:
    """Rejects an empty PHP version; which versions are offered is the API's call."""
    if not php_version:
        raise ValueError("php_version is required")


def _mail_payload(email_domain_id: str, local_part: str) -> dict[str, Any]:
    """Validates the address a site sends as and shapes it into the request body."""
    if not email_domain_id:
        raise ValueError("email_domain_id is required")
    if not local_part:
        raise ValueError("local_part is required")

    return {"emailDomainId": email_domain_id, "localPart": local_part}


def _require_domain_id(domain_id: str) -> None:
    """Rejects an empty domain id before it becomes a malformed route."""
    if not domain_id:
        raise ValueError("domain_id is required")


def _behaviour(
    kind: str | None,
    path: str | None,
    redirect_target: str | None,
    redirect_status: int | None,
) -> dict[str, Any]:
    """Shapes what a hostname does into the request body, leaving out what was not set.

    Which fields fit which kind is the API's call; it answers 400 with the reason.
    """
    body: dict[str, Any] = {}
    if kind is not None:
        body["kind"] = kind
    if path is not None:
        body["path"] = path
    if redirect_target is not None:
        body["redirectTarget"] = redirect_target
    if redirect_status is not None:
        body["redirectStatus"] = redirect_status
    return body


def _attach_payload(
    hostname: str,
    kind: str | None,
    path: str | None,
    redirect_target: str | None,
    redirect_status: int | None,
) -> dict[str, Any]:
    """Validates an attach's hostname and shapes the request body."""
    if not hostname:
        raise ValueError("hostname is required")
    return {
        "hostname": hostname,
        **_behaviour(kind, path, redirect_target, redirect_status),
    }


def _update_payload(
    kind: str | None,
    path: str | None,
    redirect_target: str | None,
    redirect_status: int | None,
) -> dict[str, Any]:
    """The whole behaviour for a change, a website unless another kind is given."""
    return {"kind": "SITE", **_behaviour(kind, path, redirect_target, redirect_status)}


class HostingService:
    """Synchronous operations on a project's shared hosting sites."""

    def __init__(self, transport: Transport, config: ClientConfig) -> None:
        """Binds the namespace to the client's transport and resolved configuration."""
        self._transport = transport
        self._config = config

    def _base_path(self, project_id: str | None) -> str:
        """Builds the collection route for the resolved project."""
        project = resolve_project_id(self._config, project_id)
        return f"/v1/projects/{project}/hosting/shared"

    def list(self, *, project_id: str | None = None) -> dict[str, Any]:
        """Lists every hosting site in the project that has not been deprovisioned."""
        result: dict[str, Any] = self._transport.request(
            "GET", self._base_path(project_id)
        )
        return result

    def get(
        self, site_id: str, *, credentials: bool = False, project_id: str | None = None
    ) -> dict[str, Any]:
        """Fetches one site, with its ``sftpPassword`` when ``credentials`` is true.

        The password needs only the ``hosting:read`` scope, so guard the key
        accordingly.
        """
        _require_site_id(site_id)

        result: dict[str, Any] = self._transport.request(
            "GET",
            f"{self._base_path(project_id)}/{site_id}",
            params=_credentials_params(credentials),
        )
        return result

    def access(self, site_id: str, *, project_id: str | None = None) -> dict[str, Any]:
        """Fetches the host, port and username for SFTP and SSH."""
        _require_site_id(site_id)

        result: dict[str, Any] = self._transport.request(
            "GET", f"{self._base_path(project_id)}/{site_id}/access"
        )
        return result

    def delete(self, site_id: str, *, project_id: str | None = None) -> dict[str, Any]:
        """Permanently deletes a hosting site. This cannot be undone."""
        _require_site_id(site_id)

        result: dict[str, Any] = self._transport.request(
            "DELETE", f"{self._base_path(project_id)}/{site_id}"
        )
        return result

    def prices(self, *, project_id: str | None = None) -> dict[str, Any]:
        """Lists each tier's ``monthly`` and ``yearly`` price, with its ``currency``.

        Amounts are in minor units; ``yearly`` is null for a tier not offered by
        the year.
        """
        result: dict[str, Any] = self._transport.request(
            "GET", f"{self._base_path(project_id)}/prices"
        )
        return result

    def preview(
        self,
        *,
        tier: str,
        extra_storage_gb: int = 0,
        billing_interval: str | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Prices a site on ``tier``, plus any extra storage, without creating it.

        The ``monthly`` charge is exact. ``dueToday`` is an estimate for a project
        that already has a subscription, because the real charge is prorated onto
        it. Amounts are integers in minor units; ``monthly`` excludes tax.
        ``billing_interval="YEAR"`` prices a year paid upfront, adding ``yearly``
        and ``renewsAt``.
        """
        params = _preview_params(tier, extra_storage_gb, billing_interval)

        result: dict[str, Any] = self._transport.request(
            "GET", f"{self._base_path(project_id)}/preview", params=params
        )
        return result

    def create(
        self,
        *,
        site_name: str,
        tier: str | None = None,
        billing_interval: str | None = None,
        php_version: str | None = None,
        database: str | None = None,
        extra_storage_gb: int | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Creates a site, charging the project's saved card immediately.

        The charge is a prorated invoice, or the whole year with
        ``billing_interval="YEAR"``, which is not refunded; extra storage and
        backups stay monthly. A project that cannot be billed is
        refused with 402 (``ORG_PAYMENT_METHOD_REQUIRED``,
        ``BILLER_PAYMENT_METHOD_REQUIRED`` or ``PAYMENT_REQUIRED``) before anything
        is created. ``database`` names a database to create alongside the site.
        The response carries ``tenantId`` and ``status``, plus ``database`` or
        ``databaseError`` when one was asked for.
        """
        payload = _create_payload(
            site_name, tier, billing_interval, php_version, database, extra_storage_gb
        )

        result: dict[str, Any] = self._transport.request(
            "POST", self._base_path(project_id), json=payload
        )
        return result

    def set_renewal(
        self, site_id: str, *, renew: bool, project_id: str | None = None
    ) -> dict[str, Any]:
        """Turns a yearly site's renewal off or back on.

        Off, the next year is not charged and the site, with its files and
        databases, is deleted when the paid year ends; the year already paid is
        not refunded. Answers 400 for a site paid monthly. The response carries
        ``paidUntil`` and ``renewalCancelledAt``.
        """
        _require_site_id(site_id)
        payload = _renewal_payload(renew)

        result: dict[str, Any] = self._transport.request(
            "PATCH", f"{self._base_path(project_id)}/{site_id}/renewal", json=payload
        )
        return result

    def image(self, site_id: str, *, project_id: str | None = None) -> dict[str, Any]:
        """Reads which build of the site image a site runs and what it can move to.

        The status carries ``current``, the patched ``update`` it can take (or
        ``None``), ``forcedUpdate`` with the deadline after which a critical fix is
        applied automatically, the ``rollback`` it can return to, and ``php`` with
        the versions ``set_php_version`` accepts under ``offered``.
        """
        _require_site_id(site_id)

        result: dict[str, Any] = self._transport.request(
            "GET", f"{self._base_path(project_id)}/{site_id}/image"
        )
        return result

    def update_image(
        self, site_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Moves a site to the newest patched build of its PHP version.

        The site restarts before this returns, a few seconds' interruption, and
        ``rollback_image`` restores the previous build for 7 days. Answers 409 when
        the site already runs the newest build. Returns the new image status.
        """
        _require_site_id(site_id)

        result: dict[str, Any] = self._transport.request(
            "POST", f"{self._base_path(project_id)}/{site_id}/image/update"
        )
        return result

    def rollback_image(
        self, site_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Returns a site to the build it ran before its last change, PHP included.

        Accepted until ``rollback.until`` in ``image``. The site restarts before this
        returns. A rollback cannot itself be rolled back, and rolling back a forced
        security update only postpones it. Returns the new image status.
        """
        _require_site_id(site_id)

        result: dict[str, Any] = self._transport.request(
            "POST", f"{self._base_path(project_id)}/{site_id}/image/rollback"
        )
        return result

    def set_php_version(
        self, site_id: str, *, php_version: str, project_id: str | None = None
    ) -> dict[str, Any]:
        """Moves a site to ``php_version``, onto its newest patched build.

        Only the versions in ``php.offered`` from ``image`` are accepted; the API
        owns that list. The site restarts before this returns, and
        ``rollback_image`` restores the previous version for 7 days.
        """
        _require_site_id(site_id)
        _require_php_version(php_version)

        result: dict[str, Any] = self._transport.request(
            "PATCH",
            f"{self._base_path(project_id)}/{site_id}/php-version",
            json={"phpVersion": php_version},
        )
        return result

    def mail(self, site_id: str, *, project_id: str | None = None) -> dict[str, Any]:
        """Reads whether a site's PHP ``mail()`` sends, and as whom.

        ``domains`` lists the project's verified email domains it could send from.
        """
        _require_site_id(site_id)

        result: dict[str, Any] = self._transport.request(
            "GET", f"{self._base_path(project_id)}/{site_id}/mail"
        )
        return result

    def enable_mail(
        self,
        site_id: str,
        *,
        email_domain_id: str,
        local_part: str,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Lets a site's PHP ``mail()`` send as ``<local_part>@<domain>``.

        It sends through a new SMTP credential on the verified email domain
        ``email_domain_id``, and every email is billed on the project's email plan.
        Called again with another address, it replaces the site's credential.
        Needs ``email:write`` as well as ``hosting:write``.
        """
        _require_site_id(site_id)
        payload = _mail_payload(email_domain_id, local_part)

        result: dict[str, Any] = self._transport.request(
            "PUT", f"{self._base_path(project_id)}/{site_id}/mail", json=payload
        )
        return result

    def disable_mail(
        self, site_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Stops a site sending email and deletes its SMTP credential.

        Afterwards ``mail()`` returns ``false``. Needs ``email:write`` as well as
        ``hosting:write``.
        """
        _require_site_id(site_id)

        result: dict[str, Any] = self._transport.request(
            "DELETE", f"{self._base_path(project_id)}/{site_id}/mail"
        )
        return result

    def domains(self, site_id: str, *, project_id: str | None = None) -> dict[str, Any]:
        """Lists the hostnames attached to a site, newest first, and what each does."""
        _require_site_id(site_id)

        result: dict[str, Any] = self._transport.request(
            "GET", f"{self._base_path(project_id)}/{site_id}/domains"
        )
        return result

    def attach_domain(
        self,
        site_id: str,
        *,
        hostname: str,
        kind: str | None = None,
        path: str | None = None,
        redirect_target: str | None = None,
        redirect_status: int | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Attaches one of the project's verified domains, or a subdomain of one.

        ``kind`` is ``SITE`` (the default), ``REDIRECT`` or ``PARKED``. Without
        ``path`` a website gets its own folder. ``data.dnsRecordsCreated`` says
        whether the DNS records were added for you or are yours to add.
        """
        _require_site_id(site_id)
        payload = _attach_payload(hostname, kind, path, redirect_target, redirect_status)

        result: dict[str, Any] = self._transport.request(
            "POST", f"{self._base_path(project_id)}/{site_id}/domains", json=payload
        )
        return result

    def update_domain(
        self,
        site_id: str,
        domain_id: str,
        *,
        kind: str | None = None,
        path: str | None = None,
        redirect_target: str | None = None,
        redirect_status: int | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Changes what an attached hostname does, replacing its whole behaviour.

        Called with no kind it serves its default folder. Its DNS records and
        certificate are untouched.
        """
        _require_site_id(site_id)
        _require_domain_id(domain_id)
        payload = _update_payload(kind, path, redirect_target, redirect_status)

        result: dict[str, Any] = self._transport.request(
            "PATCH",
            f"{self._base_path(project_id)}/{site_id}/domains/{domain_id}",
            json=payload,
        )
        return result

    def detach_domain(
        self, site_id: str, domain_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Detaches a hostname from a site. A folder it served stays, with its files."""
        _require_site_id(site_id)
        _require_domain_id(domain_id)

        result: dict[str, Any] = self._transport.request(
            "DELETE", f"{self._base_path(project_id)}/{site_id}/domains/{domain_id}"
        )
        return result


class AsyncHostingService:
    """Asynchronous counterpart to :class:`HostingService`."""

    def __init__(self, transport: AsyncTransport, config: ClientConfig) -> None:
        """Binds the namespace to the client's transport and resolved configuration."""
        self._transport = transport
        self._config = config

    def _base_path(self, project_id: str | None) -> str:
        """Builds the collection route for the resolved project."""
        project = resolve_project_id(self._config, project_id)
        return f"/v1/projects/{project}/hosting/shared"

    async def list(self, *, project_id: str | None = None) -> dict[str, Any]:
        """Lists every hosting site in the project that has not been deprovisioned."""
        result: dict[str, Any] = await self._transport.request(
            "GET", self._base_path(project_id)
        )
        return result

    async def get(
        self, site_id: str, *, credentials: bool = False, project_id: str | None = None
    ) -> dict[str, Any]:
        """Fetches one site, with its ``sftpPassword`` when ``credentials`` is true.

        The password needs only the ``hosting:read`` scope, so guard the key
        accordingly.
        """
        _require_site_id(site_id)

        result: dict[str, Any] = await self._transport.request(
            "GET",
            f"{self._base_path(project_id)}/{site_id}",
            params=_credentials_params(credentials),
        )
        return result

    async def access(
        self, site_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Fetches the host, port and username for SFTP and SSH."""
        _require_site_id(site_id)

        result: dict[str, Any] = await self._transport.request(
            "GET", f"{self._base_path(project_id)}/{site_id}/access"
        )
        return result

    async def delete(
        self, site_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Permanently deletes a hosting site. This cannot be undone."""
        _require_site_id(site_id)

        result: dict[str, Any] = await self._transport.request(
            "DELETE", f"{self._base_path(project_id)}/{site_id}"
        )
        return result

    async def prices(self, *, project_id: str | None = None) -> dict[str, Any]:
        """Lists each tier's ``monthly`` and ``yearly`` price, with its ``currency``.

        Amounts are in minor units; ``yearly`` is null for a tier not offered by
        the year.
        """
        result: dict[str, Any] = await self._transport.request(
            "GET", f"{self._base_path(project_id)}/prices"
        )
        return result

    async def preview(
        self,
        *,
        tier: str,
        extra_storage_gb: int = 0,
        billing_interval: str | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Prices a site on ``tier``, plus any extra storage, without creating it.

        The ``monthly`` charge is exact. ``dueToday`` is an estimate for a project
        that already has a subscription, because the real charge is prorated onto
        it. Amounts are integers in minor units; ``monthly`` excludes tax.
        ``billing_interval="YEAR"`` prices a year paid upfront, adding ``yearly``
        and ``renewsAt``.
        """
        params = _preview_params(tier, extra_storage_gb, billing_interval)

        result: dict[str, Any] = await self._transport.request(
            "GET", f"{self._base_path(project_id)}/preview", params=params
        )
        return result

    async def create(
        self,
        *,
        site_name: str,
        tier: str | None = None,
        billing_interval: str | None = None,
        php_version: str | None = None,
        database: str | None = None,
        extra_storage_gb: int | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Creates a site, charging the project's saved card immediately.

        The charge is a prorated invoice, or the whole year with
        ``billing_interval="YEAR"``, which is not refunded; extra storage and
        backups stay monthly. A project that cannot be billed is
        refused with 402 (``ORG_PAYMENT_METHOD_REQUIRED``,
        ``BILLER_PAYMENT_METHOD_REQUIRED`` or ``PAYMENT_REQUIRED``) before anything
        is created. ``database`` names a database to create alongside the site.
        The response carries ``tenantId`` and ``status``, plus ``database`` or
        ``databaseError`` when one was asked for.
        """
        payload = _create_payload(
            site_name, tier, billing_interval, php_version, database, extra_storage_gb
        )

        result: dict[str, Any] = await self._transport.request(
            "POST", self._base_path(project_id), json=payload
        )
        return result

    async def set_renewal(
        self, site_id: str, *, renew: bool, project_id: str | None = None
    ) -> dict[str, Any]:
        """Turns a yearly site's renewal off or back on.

        Off, the next year is not charged and the site, with its files and
        databases, is deleted when the paid year ends; the year already paid is
        not refunded. Answers 400 for a site paid monthly. The response carries
        ``paidUntil`` and ``renewalCancelledAt``.
        """
        _require_site_id(site_id)
        payload = _renewal_payload(renew)

        result: dict[str, Any] = await self._transport.request(
            "PATCH", f"{self._base_path(project_id)}/{site_id}/renewal", json=payload
        )
        return result

    async def image(
        self, site_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Reads which build of the site image a site runs and what it can move to.

        The status carries ``current``, the patched ``update`` it can take (or
        ``None``), ``forcedUpdate`` with the deadline after which a critical fix is
        applied automatically, the ``rollback`` it can return to, and ``php`` with
        the versions ``set_php_version`` accepts under ``offered``.
        """
        _require_site_id(site_id)

        result: dict[str, Any] = await self._transport.request(
            "GET", f"{self._base_path(project_id)}/{site_id}/image"
        )
        return result

    async def update_image(
        self, site_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Moves a site to the newest patched build of its PHP version.

        The site restarts before this returns, a few seconds' interruption, and
        ``rollback_image`` restores the previous build for 7 days. Answers 409 when
        the site already runs the newest build. Returns the new image status.
        """
        _require_site_id(site_id)

        result: dict[str, Any] = await self._transport.request(
            "POST", f"{self._base_path(project_id)}/{site_id}/image/update"
        )
        return result

    async def rollback_image(
        self, site_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Returns a site to the build it ran before its last change, PHP included.

        Accepted until ``rollback.until`` in ``image``. The site restarts before this
        returns. A rollback cannot itself be rolled back, and rolling back a forced
        security update only postpones it. Returns the new image status.
        """
        _require_site_id(site_id)

        result: dict[str, Any] = await self._transport.request(
            "POST", f"{self._base_path(project_id)}/{site_id}/image/rollback"
        )
        return result

    async def set_php_version(
        self, site_id: str, *, php_version: str, project_id: str | None = None
    ) -> dict[str, Any]:
        """Moves a site to ``php_version``, onto its newest patched build.

        Only the versions in ``php.offered`` from ``image`` are accepted; the API
        owns that list. The site restarts before this returns, and
        ``rollback_image`` restores the previous version for 7 days.
        """
        _require_site_id(site_id)
        _require_php_version(php_version)

        result: dict[str, Any] = await self._transport.request(
            "PATCH",
            f"{self._base_path(project_id)}/{site_id}/php-version",
            json={"phpVersion": php_version},
        )
        return result

    async def mail(
        self, site_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Reads whether a site's PHP ``mail()`` sends, and as whom.

        ``domains`` lists the project's verified email domains it could send from.
        """
        _require_site_id(site_id)

        result: dict[str, Any] = await self._transport.request(
            "GET", f"{self._base_path(project_id)}/{site_id}/mail"
        )
        return result

    async def enable_mail(
        self,
        site_id: str,
        *,
        email_domain_id: str,
        local_part: str,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Lets a site's PHP ``mail()`` send as ``<local_part>@<domain>``.

        It sends through a new SMTP credential on the verified email domain
        ``email_domain_id``, and every email is billed on the project's email plan.
        Called again with another address, it replaces the site's credential.
        Needs ``email:write`` as well as ``hosting:write``.
        """
        _require_site_id(site_id)
        payload = _mail_payload(email_domain_id, local_part)

        result: dict[str, Any] = await self._transport.request(
            "PUT", f"{self._base_path(project_id)}/{site_id}/mail", json=payload
        )
        return result

    async def disable_mail(
        self, site_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Stops a site sending email and deletes its SMTP credential.

        Afterwards ``mail()`` returns ``false``. Needs ``email:write`` as well as
        ``hosting:write``.
        """
        _require_site_id(site_id)

        result: dict[str, Any] = await self._transport.request(
            "DELETE", f"{self._base_path(project_id)}/{site_id}/mail"
        )
        return result

    async def domains(
        self, site_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Lists the hostnames attached to a site, newest first, and what each does."""
        _require_site_id(site_id)

        result: dict[str, Any] = await self._transport.request(
            "GET", f"{self._base_path(project_id)}/{site_id}/domains"
        )
        return result

    async def attach_domain(
        self,
        site_id: str,
        *,
        hostname: str,
        kind: str | None = None,
        path: str | None = None,
        redirect_target: str | None = None,
        redirect_status: int | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Attaches one of the project's verified domains, or a subdomain of one.

        ``kind`` is ``SITE`` (the default), ``REDIRECT`` or ``PARKED``. Without
        ``path`` a website gets its own folder. ``data.dnsRecordsCreated`` says
        whether the DNS records were added for you or are yours to add.
        """
        _require_site_id(site_id)
        payload = _attach_payload(hostname, kind, path, redirect_target, redirect_status)

        result: dict[str, Any] = await self._transport.request(
            "POST", f"{self._base_path(project_id)}/{site_id}/domains", json=payload
        )
        return result

    async def update_domain(
        self,
        site_id: str,
        domain_id: str,
        *,
        kind: str | None = None,
        path: str | None = None,
        redirect_target: str | None = None,
        redirect_status: int | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Changes what an attached hostname does, replacing its whole behaviour.

        Called with no kind it serves its default folder. Its DNS records and
        certificate are untouched.
        """
        _require_site_id(site_id)
        _require_domain_id(domain_id)
        payload = _update_payload(kind, path, redirect_target, redirect_status)

        result: dict[str, Any] = await self._transport.request(
            "PATCH",
            f"{self._base_path(project_id)}/{site_id}/domains/{domain_id}",
            json=payload,
        )
        return result

    async def detach_domain(
        self, site_id: str, domain_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Detaches a hostname from a site. A folder it served stays, with its files."""
        _require_site_id(site_id)
        _require_domain_id(domain_id)

        result: dict[str, Any] = await self._transport.request(
            "DELETE", f"{self._base_path(project_id)}/{site_id}/domains/{domain_id}"
        )
        return result
