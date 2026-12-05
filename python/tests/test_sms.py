import json

import pytest

import cosmoner._transport
from cosmoner import AsyncCosmoner, Cosmoner, ServerError

BASE = "https://api.test.dev/v1/projects/proj-1/sms"

MESSAGE = {
    "id": "sms_1",
    "from": "Acme",
    "to": "+46701234567",
    "country": "SE",
    "parts": 1,
    "price": 70,
    "currency": "SEK",
    "status": "SENDING",
    "failureReason": None,
    "failureCode": None,
    "createdAt": "2026-12-01T09:00:00.000Z",
    "deliveredAt": None,
}

SENDER = {
    "id": "snd_1",
    "name": "Acme",
    "status": "APPROVED",
    "purpose": "Order confirmations for Acme customers",
    "rejectionReason": None,
    "createdAt": "2026-12-01T09:00:00.000Z",
    "reviewedAt": "2026-12-01T09:00:00.000Z",
    "revokedAt": None,
    "reviewedAutomatically": True,
    "reviewTicketId": None,
}

SENT = {"message": MESSAGE, "balance": 9930}


@pytest.fixture()
def client():
    """Provide a Cosmoner client configured for testing, with retries disabled."""
    return Cosmoner(
        api_key="key-123",
        project_id="proj-1",
        base_url="https://api.test.dev",
        max_retries=0,
    )


def _ok(data):
    return {"success": True, "data": data}


class TestSmsValidation:
    """Tests for client-side argument validation."""

    @pytest.mark.parametrize(
        ("kwargs", "error"),
        [
            ({"from_": "", "to": "+46701234567", "message": "Hi"}, "from_ is required"),
            ({"from_": "Acme", "to": "", "message": "Hi"}, "to is required"),
            (
                {"from_": "Acme", "to": "+46701234567", "message": ""},
                "message is required",
            ),
        ],
    )
    def test_send_rejects_missing_arguments(self, client, kwargs, error):
        with pytest.raises(ValueError, match=error):
            client.sms.send(**kwargs)

    def test_rejects_empty_ids(self, client):
        with pytest.raises(ValueError, match="message_id is required"):
            client.sms.get_message("")
        with pytest.raises(ValueError, match="sender_id is required"):
            client.sms.delete_sender("")
        with pytest.raises(ValueError, match="sender_id is required"):
            client.sms.request_sender_review("", message="x")

    def test_sender_arguments_are_required(self, client):
        with pytest.raises(ValueError, match="name is required"):
            client.sms.create_sender(name="", purpose="Order confirmations")
        with pytest.raises(ValueError, match="purpose is required"):
            client.sms.create_sender(name="Acme", purpose="")
        with pytest.raises(ValueError, match="message is required"):
            client.sms.request_sender_review("snd_1", message="")

    @pytest.mark.parametrize("amount", [0, -5, 1.5, True])
    def test_rejects_an_amount_that_is_not_a_positive_integer(self, client, amount):
        with pytest.raises(ValueError, match="amount must be a positive integer"):
            client.sms.create_top_up(amount=amount)
        with pytest.raises(ValueError, match="amount must be a positive integer"):
            client.sms.preview_top_up(amount=amount)

    def test_enabling_auto_top_up_needs_a_threshold_and_amount(self, client):
        with pytest.raises(ValueError, match="threshold is required when enabled"):
            client.sms.set_auto_top_up(enabled=True, amount=10000)
        with pytest.raises(ValueError, match="amount is required when enabled"):
            client.sms.set_auto_top_up(enabled=True, threshold=0)
        with pytest.raises(ValueError, match="threshold must be a non-negative integer"):
            client.sms.set_auto_top_up(enabled=True, threshold=-1, amount=10)


class TestSms:
    """Tests for SMS requests via mocked HTTP."""

    def test_send_posts_the_message(self, client, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/messages", method="POST", status_code=201, json=_ok(SENT)
        )

        result = client.sms.send(
            from_="Acme", to="+46701234567", message="Your order shipped"
        )

        assert result["data"] == SENT
        request = httpx_mock.get_request()
        assert json.loads(request.content) == {
            "from": "Acme",
            "to": "+46701234567",
            "message": "Your order shipped",
        }
        assert request.headers["Idempotency-Key"]

    def test_send_uses_the_callers_idempotency_key(self, client, httpx_mock):
        httpx_mock.add_response(json=_ok(SENT))

        client.sms.send(
            from_="Acme", to="+46701234567", message="Hi", idempotency_key="order-42"
        )

        assert httpx_mock.get_request().headers["Idempotency-Key"] == "order-42"

    def test_send_retries_a_5xx_with_the_same_key(self, httpx_mock, monkeypatch):
        monkeypatch.setattr(cosmoner._transport.time, "sleep", lambda _: None)
        httpx_mock.add_response(
            status_code=503,
            json={"success": False, "error": {"code": "SMS_UNAVAILABLE"}},
        )
        httpx_mock.add_response(json=_ok(SENT))
        retrying = Cosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=1,
        )

        result = retrying.sms.send(from_="Acme", to="+46701234567", message="Hi")

        first, second = httpx_mock.get_requests()
        assert first.headers["Idempotency-Key"] == second.headers["Idempotency-Key"]
        assert result["data"]["balance"] == 9930

    def test_buying_credit_is_not_retried_after_a_5xx(self, httpx_mock, monkeypatch):
        monkeypatch.setattr(cosmoner._transport.time, "sleep", lambda _: None)
        httpx_mock.add_response(
            status_code=502, json={"success": False, "error": {"code": "BAD_GATEWAY"}}
        )
        retrying = Cosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=2,
        )

        with pytest.raises(ServerError):
            retrying.sms.create_top_up(amount=10000)

        assert len(httpx_mock.get_requests()) == 1

    def test_reads_the_account_and_messages(self, client, httpx_mock):
        httpx_mock.add_response(url=BASE, json=_ok({"balance": 10000}))
        httpx_mock.add_response(
            url=f"{BASE}/messages", json=_ok({"items": [MESSAGE], "nextCursor": None})
        )
        httpx_mock.add_response(
            url=f"{BASE}/messages?limit=20&cursor=sms_9",
            json=_ok({"items": [], "nextCursor": None}),
        )
        httpx_mock.add_response(url=f"{BASE}/messages/sms_1", json=_ok(MESSAGE))

        assert client.sms.account()["data"] == {"balance": 10000}
        assert client.sms.list_messages()["data"]["items"] == [MESSAGE]
        client.sms.list_messages(limit=20, cursor="sms_9")
        assert client.sms.get_message("sms_1")["data"] == MESSAGE

    def test_manages_senders(self, client, httpx_mock):
        httpx_mock.add_response(url=f"{BASE}/senders", method="GET", json=_ok([SENDER]))
        httpx_mock.add_response(
            url=f"{BASE}/senders", method="POST", status_code=201, json=_ok(SENDER)
        )
        httpx_mock.add_response(
            url=f"{BASE}/senders/snd_1/review-request",
            method="POST",
            status_code=201,
            json=_ok({**SENDER, "reviewTicketId": "tkt_1"}),
        )
        httpx_mock.add_response(
            url=f"{BASE}/senders/snd_1", method="DELETE", json=_ok(None)
        )

        client.sms.list_senders()
        client.sms.create_sender(
            name="Acme", purpose="Order confirmations for Acme customers"
        )
        reviewed = client.sms.request_sender_review(
            "snd_1", message="Acme AB owns this trademark."
        )
        deleted = client.sms.delete_sender("snd_1")

        requests = httpx_mock.get_requests()
        assert json.loads(requests[1].content) == {
            "name": "Acme",
            "purpose": "Order confirmations for Acme customers",
        }
        assert json.loads(requests[2].content) == {
            "message": "Acme AB owns this trademark."
        }
        assert reviewed["data"]["reviewTicketId"] == "tkt_1"
        assert deleted is None

    def test_top_ups(self, client, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/top-ups?limit=5", json=_ok({"items": [], "nextCursor": None})
        )
        httpx_mock.add_response(
            url=f"{BASE}/top-ups/preview?amount=10000",
            json=_ok({"amount": 10000, "tax": 2500, "total": 12500}),
        )
        httpx_mock.add_response(
            url=f"{BASE}/top-ups",
            method="POST",
            status_code=201,
            json=_ok({"id": "tu_1", "status": "PAID"}),
        )

        client.sms.list_top_ups(limit=5)
        client.sms.preview_top_up(amount=10000)
        client.sms.create_top_up(amount=10000)

        assert json.loads(httpx_mock.get_requests()[2].content) == {"amount": 10000}

    def test_sets_auto_top_up(self, client, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/auto-top-up", method="PUT", json=_ok({"balance": 0})
        )
        httpx_mock.add_response(
            url=f"{BASE}/auto-top-up", method="PUT", json=_ok({"balance": 0})
        )

        client.sms.set_auto_top_up(enabled=True, threshold=2000, amount=10000)
        client.sms.set_auto_top_up(enabled=False)

        first, second = httpx_mock.get_requests()
        assert json.loads(first.content) == {
            "enabled": True,
            "threshold": 2000,
            "amount": 10000,
        }
        assert json.loads(second.content) == {"enabled": False}

    def test_uses_the_project_a_call_names(self, client, httpx_mock):
        httpx_mock.add_response(
            url="https://api.test.dev/v1/projects/proj-2/sms/senders", json=_ok([])
        )

        client.sms.list_senders(project_id="proj-2")


class TestAsyncSms:
    """Tests for the async SMS namespace."""

    async def test_sends_and_reads(self, httpx_mock):
        httpx_mock.add_response(
            url=f"{BASE}/messages", method="POST", status_code=201, json=_ok(SENT)
        )
        httpx_mock.add_response(url=f"{BASE}/senders", json=_ok([SENDER]))
        httpx_mock.add_response(
            url=f"{BASE}/auto-top-up", method="PUT", json=_ok({"balance": 0})
        )

        async with AsyncCosmoner(
            api_key="key-123",
            project_id="proj-1",
            base_url="https://api.test.dev",
            max_retries=0,
        ) as client:
            sent = await client.sms.send(
                from_="Acme", to="+46701234567", message="Hi", idempotency_key="k-1"
            )
            senders = await client.sms.list_senders()
            await client.sms.set_auto_top_up(enabled=False)

        assert sent["data"] == SENT
        assert senders["data"] == [SENDER]
        assert httpx_mock.get_requests()[0].headers["Idempotency-Key"] == "k-1"

    async def test_rejects_bad_arguments(self):
        async with AsyncCosmoner(
            api_key="key-123", project_id="proj-1", max_retries=0
        ) as client:
            with pytest.raises(ValueError, match="to is required"):
                await client.sms.send(from_="Acme", to="", message="Hi")
            with pytest.raises(ValueError, match="amount must be a positive integer"):
                await client.sms.create_top_up(amount=0)
