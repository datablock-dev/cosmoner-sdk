"""SMS service namespace — text messages sent from a project's prepaid balance.

Covers the sender names messages go out under and the credit that pays for them.
Amounts are whole minor units (öre or cents) of the project's billing currency,
before VAT.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ._config import ClientConfig, resolve_project_id
from ._transport import AsyncTransport, Transport


def _require(field: str, value: str) -> None:
    """Rejects an empty required argument before anything is sent."""
    if not value:
        raise ValueError(f"{field} is required")


def _segment(field: str, value: str) -> str:
    """Rejects an empty id and encodes it as one path segment."""
    _require(field, value)
    return quote(value, safe="")


def _require_amount(field: str, value: int, *, allow_zero: bool = False) -> None:
    """Rejects an amount the API could never accept. bool is an int, so it is refused."""
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or value < (0 if allow_zero else 1)
    ):
        kind = "non-negative" if allow_zero else "positive"
        raise ValueError(f"{field} must be a {kind} integer")


def _send_payload(from_: str, to: str, message: str) -> dict[str, Any]:
    """Validates send arguments and shapes them into the API request body."""
    _require("from_", from_)
    _require("to", to)
    _require("message", message)
    return {"from": from_, "to": to, "message": message}


def _sender_payload(name: str, purpose: str) -> dict[str, Any]:
    """Validates sender arguments and shapes them into the API request body."""
    _require("name", name)
    _require("purpose", purpose)
    return {"name": name, "purpose": purpose}


def _auto_top_up_payload(
    enabled: bool, threshold: int | None, amount: int | None
) -> dict[str, Any]:
    """Validates auto top-up settings; a threshold and amount are needed to enable it."""
    if not isinstance(enabled, bool):
        raise ValueError("enabled must be a bool")
    if enabled and threshold is None:
        raise ValueError("threshold is required when enabled")
    if enabled and amount is None:
        raise ValueError("amount is required when enabled")

    payload: dict[str, Any] = {"enabled": enabled}
    if threshold is not None:
        _require_amount("threshold", threshold, allow_zero=True)
        payload["threshold"] = threshold
    if amount is not None:
        _require_amount("amount", amount)
        payload["amount"] = amount
    return payload


def _page_params(limit: int | None, cursor: str | None) -> dict[str, Any] | None:
    """The page size and cursor both lists take, leaving out the absent ones."""
    params: dict[str, Any] = {}
    if limit is not None:
        params["limit"] = limit
    if cursor:
        params["cursor"] = cursor
    return params or None


class SmsService:
    """Synchronous SMS operations for a project.

    Reads need ``sms:read``, and sending and managing senders ``sms:write``.
    Buying credit charges the project's card, so :meth:`create_top_up` and
    :meth:`set_auto_top_up` need ``billing:write`` instead, and
    :meth:`preview_top_up` ``billing:read``. Answers 404 throughout while SMS is
    not enabled for the project.
    """

    def __init__(self, transport: Transport, config: ClientConfig) -> None:
        """Binds the namespace to the client's transport and resolved configuration."""
        self._transport = transport
        self._config = config

    def _base_path(self, project_id: str | None) -> str:
        """Builds the collection route for the resolved project."""
        return f"/v1/projects/{resolve_project_id(self._config, project_id)}/sms"

    def account(self, *, project_id: str | None = None) -> dict[str, Any]:
        """Reads the balance, auto top-up, daily limit and per-destination prices."""
        result: dict[str, Any] = self._transport.request(
            "GET", self._base_path(project_id)
        )
        return result

    def send(
        self,
        *,
        from_: str,
        to: str,
        message: str,
        idempotency_key: str | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Sends one SMS, paid for from the balance, with the message and balance left.

        ``from_`` is an approved sender name of the project and ``to`` the
        recipient's mobile number in E.164, such as ``+46701234567``. A longer
        ``message`` is sent as several parts, up to six, each charged.

        Safe to retry: every send carries an idempotency key, so a timeout or 5xx
        is retried, and a repeat returns the message already sent rather than
        sending and charging again. Pass ``idempotency_key`` (1 to 255 printable
        ASCII characters) to extend that across calls; reusing one for different
        content is a 409.
        """
        payload = _send_payload(from_, to, message)

        result: dict[str, Any] = self._transport.request(
            "POST",
            f"{self._base_path(project_id)}/messages",
            json=payload,
            idempotency_key=idempotency_key or None,
            retry_non_idempotent=True,
        )
        return result

    def list_messages(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Lists one page of sent messages, newest first.

        ``limit`` is 1 to 100 (the API defaults to 50). Pass the page's
        ``nextCursor`` as ``cursor`` for the next one.
        """
        result: dict[str, Any] = self._transport.request(
            "GET",
            f"{self._base_path(project_id)}/messages",
            params=_page_params(limit, cursor),
        )
        return result

    def get_message(
        self, message_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Reads one message, with its delivery status."""
        segment = _segment("message_id", message_id)

        result: dict[str, Any] = self._transport.request(
            "GET", f"{self._base_path(project_id)}/messages/{segment}"
        )
        return result

    def list_senders(self, *, project_id: str | None = None) -> dict[str, Any]:
        """Lists the project's sender names, at every stage of review."""
        result: dict[str, Any] = self._transport.request(
            "GET", f"{self._base_path(project_id)}/senders"
        )
        return result

    def create_sender(
        self, *, name: str, purpose: str, project_id: str | None = None
    ) -> dict[str, Any]:
        """Asks for a sender name: a letter, then 2 to 10 letters or digits.

        ``purpose`` (10 to 500 characters) says who the name stands for and what
        will be sent. A name that fits the project's verified domains may be
        approved or rejected at once; otherwise it waits as ``PENDING`` for a
        person. Only an ``APPROVED`` name can send.
        """
        payload = _sender_payload(name, purpose)

        result: dict[str, Any] = self._transport.request(
            "POST", f"{self._base_path(project_id)}/senders", json=payload
        )
        return result

    def request_sender_review(
        self, sender_id: str, *, message: str, project_id: str | None = None
    ) -> dict[str, Any]:
        """Asks a person to review a name that was rejected automatically.

        ``message`` (20 to 2,000 characters) says whose the name is and how the
        project is connected to it. Opens a support ticket and returns the sender
        with ``reviewTicketId`` set. 409 when the name was not rejected
        automatically, or a review was already asked for.
        """
        segment = _segment("sender_id", sender_id)
        _require("message", message)

        result: dict[str, Any] = self._transport.request(
            "POST",
            f"{self._base_path(project_id)}/senders/{segment}/review-request",
            json={"message": message},
        )
        return result

    def delete_sender(self, sender_id: str, *, project_id: str | None = None) -> None:
        """Removes a pending or approved sender name; nothing more can be sent under it.

        A rejected name stays on the project: deleting one is a 409.
        """
        segment = _segment("sender_id", sender_id)

        self._transport.request(
            "DELETE", f"{self._base_path(project_id)}/senders/{segment}"
        )

    def list_top_ups(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Lists one page of top-ups, newest first, paged like :meth:`list_messages`."""
        result: dict[str, Any] = self._transport.request(
            "GET",
            f"{self._base_path(project_id)}/top-ups",
            params=_page_params(limit, cursor),
        )
        return result

    def preview_top_up(
        self, *, amount: int, project_id: str | None = None
    ) -> dict[str, Any]:
        """Prices a top-up without buying it.

        Returns the tax, any account credit applied, and what the card would be
        charged.
        """
        _require_amount("amount", amount)

        result: dict[str, Any] = self._transport.request(
            "GET",
            f"{self._base_path(project_id)}/top-ups/preview",
            params={"amount": amount},
        )
        return result

    def create_top_up(
        self, *, amount: int, project_id: str | None = None
    ) -> dict[str, Any]:
        """Buys credit now, charging the project's card.

        The top-up comes back ``PAID``, or ``PENDING`` with a ``paymentUrl`` when
        the card asks for confirmation. Not retried on a timeout or 5xx, since the
        charge may have gone through: check :meth:`list_top_ups` first.
        """
        _require_amount("amount", amount)

        result: dict[str, Any] = self._transport.request(
            "POST", f"{self._base_path(project_id)}/top-ups", json={"amount": amount}
        )
        return result

    def set_auto_top_up(
        self,
        *,
        enabled: bool,
        threshold: int | None = None,
        amount: int | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Turns automatic top-ups on or off and returns the account as it now stands.

        While on, a send that leaves the balance below ``threshold`` buys
        ``amount`` more, charging the project's card. Both are required to
        enable it, and ``amount`` must be greater than ``threshold``.
        """
        payload = _auto_top_up_payload(enabled, threshold, amount)

        result: dict[str, Any] = self._transport.request(
            "PUT", f"{self._base_path(project_id)}/auto-top-up", json=payload
        )
        return result


class AsyncSmsService:
    """Asynchronous counterpart to :class:`SmsService`."""

    def __init__(self, transport: AsyncTransport, config: ClientConfig) -> None:
        """Binds the namespace to the client's transport and resolved configuration."""
        self._transport = transport
        self._config = config

    def _base_path(self, project_id: str | None) -> str:
        """Builds the collection route for the resolved project."""
        return f"/v1/projects/{resolve_project_id(self._config, project_id)}/sms"

    async def account(self, *, project_id: str | None = None) -> dict[str, Any]:
        """Reads the balance, auto top-up, daily limit and per-destination prices."""
        result: dict[str, Any] = await self._transport.request(
            "GET", self._base_path(project_id)
        )
        return result

    async def send(
        self,
        *,
        from_: str,
        to: str,
        message: str,
        idempotency_key: str | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Sends one SMS, paid for from the balance, with the message and balance left.

        ``from_`` is an approved sender name of the project and ``to`` the
        recipient's mobile number in E.164, such as ``+46701234567``. A longer
        ``message`` is sent as several parts, up to six, each charged.

        Safe to retry: every send carries an idempotency key, so a timeout or 5xx
        is retried, and a repeat returns the message already sent rather than
        sending and charging again. Pass ``idempotency_key`` (1 to 255 printable
        ASCII characters) to extend that across calls; reusing one for different
        content is a 409.
        """
        payload = _send_payload(from_, to, message)

        result: dict[str, Any] = await self._transport.request(
            "POST",
            f"{self._base_path(project_id)}/messages",
            json=payload,
            idempotency_key=idempotency_key or None,
            retry_non_idempotent=True,
        )
        return result

    async def list_messages(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Lists one page of sent messages, newest first.

        ``limit`` is 1 to 100 (the API defaults to 50). Pass the page's
        ``nextCursor`` as ``cursor`` for the next one.
        """
        result: dict[str, Any] = await self._transport.request(
            "GET",
            f"{self._base_path(project_id)}/messages",
            params=_page_params(limit, cursor),
        )
        return result

    async def get_message(
        self, message_id: str, *, project_id: str | None = None
    ) -> dict[str, Any]:
        """Reads one message, with its delivery status."""
        segment = _segment("message_id", message_id)

        result: dict[str, Any] = await self._transport.request(
            "GET", f"{self._base_path(project_id)}/messages/{segment}"
        )
        return result

    async def list_senders(self, *, project_id: str | None = None) -> dict[str, Any]:
        """Lists the project's sender names, at every stage of review."""
        result: dict[str, Any] = await self._transport.request(
            "GET", f"{self._base_path(project_id)}/senders"
        )
        return result

    async def create_sender(
        self, *, name: str, purpose: str, project_id: str | None = None
    ) -> dict[str, Any]:
        """Asks for a sender name: a letter, then 2 to 10 letters or digits.

        ``purpose`` (10 to 500 characters) says who the name stands for and what
        will be sent. A name that fits the project's verified domains may be
        approved or rejected at once; otherwise it waits as ``PENDING`` for a
        person. Only an ``APPROVED`` name can send.
        """
        payload = _sender_payload(name, purpose)

        result: dict[str, Any] = await self._transport.request(
            "POST", f"{self._base_path(project_id)}/senders", json=payload
        )
        return result

    async def request_sender_review(
        self, sender_id: str, *, message: str, project_id: str | None = None
    ) -> dict[str, Any]:
        """Asks a person to review a name that was rejected automatically.

        ``message`` (20 to 2,000 characters) says whose the name is and how the
        project is connected to it. Opens a support ticket and returns the sender
        with ``reviewTicketId`` set. 409 when the name was not rejected
        automatically, or a review was already asked for.
        """
        segment = _segment("sender_id", sender_id)
        _require("message", message)

        result: dict[str, Any] = await self._transport.request(
            "POST",
            f"{self._base_path(project_id)}/senders/{segment}/review-request",
            json={"message": message},
        )
        return result

    async def delete_sender(
        self, sender_id: str, *, project_id: str | None = None
    ) -> None:
        """Removes a pending or approved sender name; nothing more can be sent under it.

        A rejected name stays on the project: deleting one is a 409.
        """
        segment = _segment("sender_id", sender_id)

        await self._transport.request(
            "DELETE", f"{self._base_path(project_id)}/senders/{segment}"
        )

    async def list_top_ups(
        self,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Lists one page of top-ups, newest first, paged like :meth:`list_messages`."""
        result: dict[str, Any] = await self._transport.request(
            "GET",
            f"{self._base_path(project_id)}/top-ups",
            params=_page_params(limit, cursor),
        )
        return result

    async def preview_top_up(
        self, *, amount: int, project_id: str | None = None
    ) -> dict[str, Any]:
        """Prices a top-up without buying it.

        Returns the tax, any account credit applied, and what the card would be
        charged.
        """
        _require_amount("amount", amount)

        result: dict[str, Any] = await self._transport.request(
            "GET",
            f"{self._base_path(project_id)}/top-ups/preview",
            params={"amount": amount},
        )
        return result

    async def create_top_up(
        self, *, amount: int, project_id: str | None = None
    ) -> dict[str, Any]:
        """Buys credit now, charging the project's card.

        The top-up comes back ``PAID``, or ``PENDING`` with a ``paymentUrl`` when
        the card asks for confirmation. Not retried on a timeout or 5xx, since the
        charge may have gone through: check :meth:`list_top_ups` first.
        """
        _require_amount("amount", amount)

        result: dict[str, Any] = await self._transport.request(
            "POST", f"{self._base_path(project_id)}/top-ups", json={"amount": amount}
        )
        return result

    async def set_auto_top_up(
        self,
        *,
        enabled: bool,
        threshold: int | None = None,
        amount: int | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Turns automatic top-ups on or off and returns the account as it now stands.

        While on, a send that leaves the balance below ``threshold`` buys
        ``amount`` more, charging the project's card. Both are required to
        enable it, and ``amount`` must be greater than ``threshold``.
        """
        payload = _auto_top_up_payload(enabled, threshold, amount)

        result: dict[str, Any] = await self._transport.request(
            "PUT", f"{self._base_path(project_id)}/auto-top-up", json=payload
        )
        return result
