"""
Health endpoint tests.

These tests verify the service starts up and /health responds correctly.
"""

import pytest


@pytest.mark.asyncio
async def test_health_returns_ok(client):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in ("ok", "degraded")
    assert "components" in data
    assert "database" in data["components"]


@pytest.mark.asyncio
async def test_health_includes_version(client):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["version"] == "0.1.0"
    assert data["service"] == "hs-code-recommendation-service"


@pytest.mark.asyncio
async def test_health_includes_timestamp(client):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert "timestamp" in data
    assert data["timestamp"]  # non-empty ISO string
