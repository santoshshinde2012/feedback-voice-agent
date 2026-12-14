"""HTTP integration: health, config, demo, reports, export, and local-only controls."""

import csv
import io
import json

import pytest
from httpx import AsyncClient


@pytest.mark.parametrize(
    "route",
    ["raw", "krisp_isolation", "krisp_split_path"],
)
async def test_demo_lifecycle_and_exports(api_client: AsyncClient, route: str) -> None:
    health = await api_client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    config = await api_client.get("/api/config")
    assert config.status_code == 200
    body = config.json()
    assert body["audio_stored"] is False
    assert body["openai_configured"] is False
    assert {item["route"] for item in body["routes"]} == {
        "raw",
        "krisp_isolation",
        "krisp_split_path",
    }
    assert "sk-" not in config.text

    started = await api_client.post(
        "/api/demo/sessions",
        json={"route": route, "pipeline": "modular", "pace_ms": 0, "wait": True},
    )
    assert started.status_code == 200
    session_id = started.json()["session_id"]
    feedback = started.json()["feedback"]
    assert feedback["route_mode"] == route
    assert feedback["csat_score"] == 4
    assert "pcm16" not in json.dumps(feedback)

    fetched = await api_client.get(f"/api/feedback/{session_id}")
    assert fetched.status_code == 200
    assert fetched.json()["session_id"] == session_id

    listed = await api_client.get("/api/feedback")
    assert any(item["session_id"] == session_id for item in listed.json()["sessions"])

    markdown = await api_client.get(f"/api/feedback/{session_id}/export.md")
    assert markdown.status_code == 200
    assert "text/markdown" in markdown.headers["content-type"]
    assert "Audio was not stored." in markdown.text
    assert "CSAT:" in markdown.text

    exported = await api_client.get(f"/api/feedback/{session_id}/export.json")
    assert exported.status_code == 200
    assert exported.json()["session_id"] == session_id


@pytest.mark.parametrize("route", ["raw", "krisp_isolation", "krisp_split_path"])
@pytest.mark.parametrize("pipeline", ["modular", "realtime"])
@pytest.mark.parametrize(
    ("scenario", "area", "score"),
    [
        ("noisy_cafe", "login", 4),
        ("open_office", "reporting", 4),
        ("quiet_checkout", "checkout", 5),
    ],
)
async def test_streaming_demo_matches_report_and_exports(
    api_client: AsyncClient, route: str, pipeline: str, scenario: str, area: str, score: int
) -> None:
    started = await api_client.post(
        "/api/demo/sessions",
        json={"route": route, "pipeline": pipeline, "scenario_id": scenario, "pace_ms": 0},
    )
    assert started.status_code == 200
    session_id = started.json()["session_id"]
    # Pace 0 finishes quickly; the backlog still replays the call.
    async with api_client.stream("GET", f"/api/demo/sessions/{session_id}/events") as response:
        assert response.status_code == 200
        chunks = []
        async for line in response.aiter_lines():
            if line.startswith("data:"):
                chunks.append(json.loads(line.removeprefix("data:")))
            if chunks and chunks[-1]["kind"] in {"done", "error"}:
                break
    kinds = [item["kind"] for item in chunks]
    assert "turn" in kinds
    assert kinds[-1] == "done"
    saved = await api_client.get(f"/api/feedback/{session_id}")
    assert saved.status_code == 200
    snapshots = [item["payload"] for item in chunks if item["kind"] == "telemetry"]
    report = saved.json()
    assert report["product_area"] == area
    assert report["csat_score"] == score
    assert report["route_mode"] == route
    assert report["pipeline_mode"] == pipeline
    assert report["transcript"] == [
        event["payload"]["turn"] for event in chunks if event["kind"] == "turn"
    ]
    assert snapshots[-1]["frames_suppressed"] == int(
        route != "raw" and scenario != "quiet_checkout"
    )
    assert snapshots[-1] == report["telemetry"]

    exported = await api_client.get(f"/api/feedback/{session_id}/export.json")
    assert exported.json() == report
    markdown = await api_client.get(f"/api/feedback/{session_id}/export.md")
    assert report["summary"] in markdown.text
    filters = {"route": route, "pipeline": pipeline, "q": area}
    found = await api_client.get("/api/feedback", params=filters)
    assert found.json()["sessions"] == [report]
    rows = await api_client.get("/api/sessions/export.csv", params=filters)
    assert [row["session_id"] for row in csv.DictReader(io.StringIO(rows.text))] == [session_id]


async def test_live_without_keys_is_refused(api_client: AsyncClient) -> None:
    response = await api_client.post(
        "/api/live/sessions",
        json={"route": "raw", "pipeline": "modular"},
    )
    assert response.status_code == 409
    assert "OPENAI_API_KEY" in response.json()["detail"]
    assert "sk-" not in response.text


async def test_cross_origin_control_is_rejected(api_client: AsyncClient) -> None:
    response = await api_client.post(
        "/api/demo/sessions",
        json={"route": "raw", "pipeline": "modular", "wait": True, "pace_ms": 0},
        headers={"origin": "https://evil.example"},
    )
    assert response.status_code == 403


async def test_scenarios_change_the_kpi_strip_and_export_as_csv(api_client: AsyncClient) -> None:
    created = []
    for scenario_id, route in (
        ("noisy_cafe", "raw"),
        ("open_office", "krisp_isolation"),
        ("quiet_checkout", "krisp_split_path"),
    ):
        response = await api_client.post(
            "/api/demo/sessions",
            json={
                "route": route,
                "pipeline": "modular",
                "scenario_id": scenario_id,
                "pace_ms": 0,
                "wait": True,
            },
        )
        assert response.status_code == 200
        created.append(response.json()["feedback"])

    areas = {item["product_area"] for item in created}
    scores = {item["csat_score"] for item in created}
    sentiments = {item["sentiment"] for item in created}
    assert areas == {"login", "reporting", "checkout"}
    assert scores == {4, 5}
    assert "positive" in sentiments
    assert "mixed" in sentiments

    stats = await api_client.get("/api/feedback/stats")
    totals = stats.json()
    assert totals["total_calls"] == 3
    assert totals["average_csat"] == 4.33
    assert totals["positive_sentiment_pct"] == 66.7
    assert totals["barge_ins_prevented"] >= 1

    session_id = created[0]["session_id"]
    fetched = await api_client.get(f"/api/sessions/{session_id}")
    assert fetched.status_code == 200
    assert fetched.json()["session_id"] == session_id

    exported = await api_client.get("/api/sessions/export.csv")
    assert exported.status_code == 200
    assert "text/csv" in exported.headers["content-type"]
    assert "csat_score" in exported.text.splitlines()[0]
    assert "login" in exported.text
    assert "reporting" in exported.text
    assert "checkout" in exported.text

    positive = await api_client.get("/api/sessions/export.csv", params={"sentiment": "positive"})
    assert "login" not in positive.text.split("csat_score", 1)[-1]
    assert "checkout" in positive.text
    assert "reporting" in positive.text


async def test_unknown_scenario_is_rejected(api_client: AsyncClient) -> None:
    response = await api_client.post(
        "/api/demo/sessions",
        json={"route": "raw", "pipeline": "modular", "scenario_id": "lobby", "wait": True},
    )
    assert response.status_code == 422


async def test_missing_report_is_404(api_client: AsyncClient) -> None:
    response = await api_client.get("/api/feedback/does-not-exist")
    assert response.status_code == 404


async def test_bad_webrtc_offer_is_rejected(api_client: AsyncClient) -> None:
    response = await api_client.post("/api/webrtc/offer", json={"sdp": "", "type": "offer"})
    assert response.status_code in {400, 409}


async def test_openapi_keeps_every_control_route(api_client: AsyncClient) -> None:
    schema = (await api_client.get("/openapi.json")).json()
    paths = schema["paths"]
    expected = {
        "/api/health": {"get"},
        "/api/ready": {"get"},
        "/api/config": {"get"},
        "/api/demo/sessions": {"post"},
        "/api/demo/sessions/{session_id}/events": {"get"},
        "/api/feedback/stats": {"get"},
        "/api/feedback": {"get"},
        "/api/feedback/{session_id}": {"get"},
        "/api/feedback/{session_id}/export.md": {"get"},
        "/api/feedback/{session_id}/export.json": {"get"},
        "/api/sessions/export.csv": {"get"},
        "/api/sessions/{session_id}": {"get"},
        "/api/live/sessions": {"post"},
        "/api/webrtc/offer": {"post", "patch"},
        "/": {"get"},
        "/studio": {"get"},
        "/reports": {"get"},
        "/system": {"get"},
        "/architecture": {"get"},
    }
    for path, methods in expected.items():
        assert methods <= set(paths[path]), path
