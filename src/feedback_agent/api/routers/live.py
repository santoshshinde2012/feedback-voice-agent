"""Live sessions and the WebRTC offer exchange."""

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from feedback_agent.api.http import enforce_rate_limit, read_json
from feedback_agent.api.security import enforce_local_control
from feedback_agent.api.throttle import SlidingWindowLimiter
from feedback_agent.application.runtime import StudioServices
from feedback_agent.domain.enums import IsolationRoute, VoicePipelineMode
from feedback_agent.domain.errors import LiveNotConfigured, OfferRejected


class LiveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: IsolationRoute
    pipeline: VoicePipelineMode


def live_router(services: StudioServices, offer_limit: SlidingWindowLimiter) -> APIRouter:
    router = APIRouter()

    @router.post("/api/live/sessions")
    async def open_live(body: LiveBody, request: Request) -> dict[str, str]:
        enforce_local_control(request)
        try:
            session_id = await services.live.open(body.route, body.pipeline)
        except LiveNotConfigured as exc:
            raise HTTPException(status_code=409, detail=f"Live call needs {exc.missing}.") from exc
        return {"session_id": session_id, "offer_path": "/api/webrtc/offer"}

    @router.post("/api/webrtc/offer")
    async def webrtc_offer(request: Request) -> dict[str, Any]:
        enforce_local_control(request)
        enforce_rate_limit(request, offer_limit, "offer")
        payload = await read_json(request)
        try:
            return await services.offers.offer(payload)
        except LiveNotConfigured as exc:
            raise HTTPException(status_code=409, detail=f"Live call needs {exc.missing}.") from exc
        except OfferRejected as exc:
            raise HTTPException(status_code=400, detail=exc.detail) from exc

    @router.patch("/api/webrtc/offer")
    async def webrtc_patch(request: Request) -> dict[str, str]:
        enforce_local_control(request)
        payload = await read_json(request)
        try:
            await services.offers.patch(payload)
        except OfferRejected as exc:
            raise HTTPException(status_code=400, detail=exc.detail) from exc
        return {"status": "ok"}

    return router
