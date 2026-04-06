"""
Classification endpoint tests.

Tests the full request → recommend → confirm → audit flow.
"""

import pytest


SAMPLE_REQUEST = {
    "nop_product_id": "test_product_001",
    "nop_vendor_id": "vendor_99",
    "product_name": "Stainless Steel Water Bottle 500ml",
    "product_description": "Double-wall vacuum insulated stainless steel bottle.",
    "product_category": "Kitchen & Dining",
    "product_attributes": {"material": "stainless steel", "capacity": "500ml"},
    "requested_by": "test_operator@example.com",
    "request_source": "manual",
}


@pytest.mark.asyncio
async def test_create_classification_request(client):
    response = await client.post("/classification/request", json=SAMPLE_REQUEST)
    assert response.status_code == 201
    data = response.json()
    assert data["nop_product_id"] == "test_product_001"
    assert data["status"] == "pending"
    assert "id" in data
    assert "created_at" in data


@pytest.mark.asyncio
async def test_recommend_returns_candidates(client):
    # Create request first
    create_response = await client.post("/classification/request", json=SAMPLE_REQUEST)
    assert create_response.status_code == 201
    request_id = create_response.json()["id"]

    # Trigger recommendation
    recommend_response = await client.post(f"/classification/{request_id}/recommend")
    assert recommend_response.status_code == 200
    data = recommend_response.json()
    assert data["classification_request_id"] == request_id
    assert data["status"] == "recommended"
    assert isinstance(data["candidates"], list)
    # Phase 1: empty candidates expected
    assert data["engine_version"] == "v1"


@pytest.mark.asyncio
async def test_confirm_selection(client):
    # Create and recommend
    create_response = await client.post("/classification/request", json=SAMPLE_REQUEST)
    request_id = create_response.json()["id"]
    await client.post(f"/classification/{request_id}/recommend")

    # Confirm with manual override (no prediction to accept yet)
    confirm_payload = {
        "selected_hs_code": "731020",
        "accepted_prediction_id": None,
        "selection_type": "manual_override",
        "confirmed_by": "ops@example.com",
        "confirmation_note": "Manual classification after review",
    }
    confirm_response = await client.post(
        f"/classification/{request_id}/confirm", json=confirm_payload
    )
    assert confirm_response.status_code == 200
    data = confirm_response.json()
    assert data["selected_hs_code"] == "731020"
    assert data["status"] == "confirmed"
    assert data["confirmed_by"] == "ops@example.com"


@pytest.mark.asyncio
async def test_double_confirm_returns_conflict(client):
    create_response = await client.post("/classification/request", json=SAMPLE_REQUEST)
    request_id = create_response.json()["id"]
    await client.post(f"/classification/{request_id}/recommend")

    confirm_payload = {
        "selected_hs_code": "731020",
        "accepted_prediction_id": None,
        "selection_type": "manual_override",
        "confirmed_by": "ops@example.com",
        "confirmation_note": None,
    }
    await client.post(f"/classification/{request_id}/confirm", json=confirm_payload)

    # Second confirm should fail
    second_confirm = await client.post(
        f"/classification/{request_id}/confirm", json=confirm_payload
    )
    assert second_confirm.status_code == 409


@pytest.mark.asyncio
async def test_audit_trail_contains_events(client):
    create_response = await client.post("/classification/request", json=SAMPLE_REQUEST)
    request_id = create_response.json()["id"]
    await client.post(f"/classification/{request_id}/recommend")

    confirm_payload = {
        "selected_hs_code": "731020",
        "accepted_prediction_id": None,
        "selection_type": "manual_override",
        "confirmed_by": "ops@example.com",
        "confirmation_note": None,
    }
    await client.post(f"/classification/{request_id}/confirm", json=confirm_payload)

    audit_response = await client.get(f"/classification/{request_id}/audit")
    assert audit_response.status_code == 200
    data = audit_response.json()
    assert data["classification_request_id"] == request_id
    event_types = [e["event_type"] for e in data["events"]]
    assert "request_created" in event_types
    assert "recommendation_generated" in event_types
    assert "user_overrode" in event_types


@pytest.mark.asyncio
async def test_unknown_request_returns_404(client):
    fake_id = "00000000-0000-0000-0000-000000000000"
    response = await client.get(f"/classification/{fake_id}/audit")
    assert response.status_code == 404
