"""Search, stats, and the typed error envelope."""

import json

from httpx import AsyncClient


async def test_filter_and_stats(api_client: AsyncClient) -> None:
    created = []
    for route in ("raw", "krisp_isolation"):
        response = await api_client.post(
            "/api/demo/sessions",
            json={"route": route, "pipeline": "modular", "pace_ms": 0, "wait": True},
        )
        assert response.status_code == 200
        created.append(response.json()["feedback"])

    listed = await api_client.get("/api/feedback", params={"route": "raw", "q": "login"})
    assert listed.status_code == 200
    sessions = listed.json()["sessions"]
    assert sessions
    assert all(item["route_mode"] == "raw" for item in sessions)
    assert all("login" in json.dumps(item).lower() for item in sessions)

    empty = await api_client.get("/api/feedback", params={"q": "zz-no-such-keyword"})
    assert empty.json()["sessions"] == []

    bad = await api_client.get("/api/feedback", params={"route": "not-a-route"})
    assert bad.status_code == 422
    body = bad.json()
    assert set(body) == {"error", "code", "detail", "request_id"}
    assert body["code"] == "validation_error"

    stats = await api_client.get("/api/feedback/stats")
    assert stats.status_code == 200
    totals = stats.json()
    assert totals["total_calls"] >= 2
    assert totals["average_csat"] >= 1
    assert totals["barge_ins_prevented"] >= 1


async def test_error_envelope_hides_nothing_secret(api_client: AsyncClient) -> None:
    missing = await api_client.get("/api/feedback/missing-session")
    assert missing.status_code == 404
    payload = missing.json()
    assert payload["code"] == "not_found"
    assert payload["request_id"]
    assert missing.headers["x-request-id"] == payload["request_id"]

    blocked = await api_client.post(
        "/api/demo/sessions",
        json={"route": "raw", "pipeline": "modular", "wait": True, "pace_ms": 0},
        headers={"origin": "https://evil.example"},
    )
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "local_only"
    assert "sk-" not in blocked.text


async def test_missing_reports_and_http_errors_use_the_same_envelope(
    api_client: AsyncClient,
) -> None:
    for path in (
        "/api/feedback/absent/export.md",
        "/api/feedback/absent/export.json",
        "/api/sessions/absent",
        "/api/unknown",
    ):
        response = await api_client.get(path)
        assert response.status_code == 404
        assert response.json()["code"] == "not_found"
        assert response.json()["request_id"] == response.headers["x-request-id"]
    response = await api_client.post("/api/feedback/stats")
    assert response.status_code == 405
    assert "GET" in response.headers["allow"]
    assert response.json()["code"] == "method_not_allowed"
