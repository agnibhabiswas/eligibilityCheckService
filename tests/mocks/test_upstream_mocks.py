"""
Mock-based tests that simulate an upstream loan origination system.

Architecture under test:
  [Upstream Service] → POST /data/{id} ──► FakeUpstreamClient.fetch_and_submit()
                                                      │
                                                      ▼
                                              POST /process  (our service)

- respx mocks the upstream HTTP responses.
- pytest-mock (mocker) mocks our internal loan_service.save_application.
- FakeUpstreamClient.fetch_and_submit() ties both together.
"""
import uuid
from typing import Any, Dict, Optional
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import respx
from faker import Faker

from tests.conftest import make_loan_payload

pytestmark = pytest.mark.integration

UPSTREAM_BASE = "http://upstream-provider.example.com"
SERVICE_API_KEY = "dev-api-key-change-in-prod"


# ── Fake upstream client ──────────────────────────────────────────────────────

class FakeUpstreamClient:
    """
    Simulates an upstream loan origination system that:
      1. Fetches raw application data from its own API.
      2. Forwards it to our POST /process endpoint.
    """

    def __init__(
        self,
        upstream_base: str = UPSTREAM_BASE,
        service_app=None,
        api_key: str = SERVICE_API_KEY,
        response_config: Optional[Dict[str, Any]] = None,
    ):
        self.upstream_base = upstream_base
        self.service_app = service_app  # ASGI app for httpx transport
        self.api_key = api_key
        self.response_config = response_config or {}

    async def fetch_from_upstream(self, application_id: str) -> Dict[str, Any]:
        async with httpx.AsyncClient() as client:
            resp = await client.get(f"{self.upstream_base}/applications/{application_id}")
        resp.raise_for_status()
        return resp.json()

    async def submit_to_service(self, payload: Dict[str, Any]) -> httpx.Response:
        transport = (
            httpx.ASGITransport(app=self.service_app)
            if self.service_app
            else None
        )
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test" if transport else "http://localhost:8000",
        ) as client:
            return await client.post(
                "/process",
                json=payload,
                headers={"X-API-Key": self.api_key},
            )

    async def fetch_and_submit(self, application_id: str) -> httpx.Response:
        data = await self.fetch_from_upstream(application_id)
        return await self.submit_to_service(data)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def fake_faker():
    return Faker()


@pytest.fixture
def asgi_app():
    from app.main import app
    return app


@pytest.fixture
def upstream_client(asgi_app):
    return FakeUpstreamClient(service_app=asgi_app)


# ── Tests ─────────────────────────────────────────────────────────────────────

@respx.mock
@pytest.mark.asyncio
async def test_upstream_sends_valid_payload(upstream_client, fake_faker, mocker):
    """Upstream returns a valid application → our service saves and returns 201."""
    payload = make_loan_payload(fake_faker)
    app_id = str(uuid.uuid4())

    # Mock the upstream HTTP call
    respx.get(f"{UPSTREAM_BASE}/applications/{app_id}").mock(
        return_value=httpx.Response(200, json=payload)
    )

    # Mock DB save to avoid needing a real Postgres in this unit context
    mock_save = mocker.patch(
        "app.services.loan_service.save_application",
        new=AsyncMock(return_value=None),
    )

    response = await upstream_client.fetch_and_submit(app_id)

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "received"
    assert body["username"] == payload["username"]
    mock_save.assert_awaited_once()


@respx.mock
@pytest.mark.asyncio
async def test_upstream_sends_partial_payload(upstream_client, fake_faker):
    """Upstream omits required fields → our service rejects with 422."""
    app_id = str(uuid.uuid4())
    partial = {"username": f"test_partial_{uuid.uuid4().hex[:6]}"}  # missing most fields

    respx.get(f"{UPSTREAM_BASE}/applications/{app_id}").mock(
        return_value=httpx.Response(200, json=partial)
    )

    response = await upstream_client.fetch_and_submit(app_id)
    assert response.status_code == 422


@respx.mock
@pytest.mark.asyncio
async def test_upstream_returns_500_raises_for_status(upstream_client):
    """When upstream returns 500, FakeUpstreamClient should raise."""
    app_id = str(uuid.uuid4())

    respx.get(f"{UPSTREAM_BASE}/applications/{app_id}").mock(
        return_value=httpx.Response(500, json={"error": "internal server error"})
    )

    with pytest.raises(httpx.HTTPStatusError):
        await upstream_client.fetch_and_submit(app_id)


@respx.mock
@pytest.mark.asyncio
async def test_upstream_network_timeout_propagates(upstream_client):
    """Network timeout from upstream propagates as an exception."""
    app_id = str(uuid.uuid4())

    respx.get(f"{UPSTREAM_BASE}/applications/{app_id}").mock(
        side_effect=httpx.ConnectTimeout("Upstream timed out")
    )

    with pytest.raises(httpx.ConnectTimeout):
        await upstream_client.fetch_and_submit(app_id)


@pytest.mark.asyncio
async def test_mock_save_application_db_failure(asgi_app, fake_faker, mocker):
    """If save_application raises, endpoint returns 500."""
    mocker.patch(
        "app.services.loan_service.save_application",
        new=AsyncMock(side_effect=Exception("DB connection lost")),
    )
    payload = make_loan_payload(fake_faker)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=asgi_app),
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/process", json=payload, headers={"X-API-Key": SERVICE_API_KEY}
        )

    assert response.status_code == 500


@pytest.mark.asyncio
async def test_mock_save_application_integrity_error(asgi_app, fake_faker, mocker):
    """IntegrityError from save_application results in 409."""
    from sqlalchemy.exc import IntegrityError

    mocker.patch(
        "app.services.loan_service.save_application",
        new=AsyncMock(side_effect=IntegrityError("Duplicate", {}, None)),
    )
    payload = make_loan_payload(fake_faker)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=asgi_app),
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/process", json=payload, headers={"X-API-Key": SERVICE_API_KEY}
        )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_fake_upstream_client_configurable_response(fake_faker, asgi_app, mocker):
    """FakeUpstreamClient.submit_to_service with a freshly mocked save."""
    mocker.patch(
        "app.services.loan_service.save_application",
        new=AsyncMock(return_value=None),
    )
    payload = make_loan_payload(fake_faker)
    client = FakeUpstreamClient(service_app=asgi_app)
    response = await client.submit_to_service(payload)
    assert response.status_code == 201
    assert response.json()["status"] == "received"
