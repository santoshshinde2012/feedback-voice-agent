"""Live sessions and the WebRTC offer exchange."""

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

from feedback_agent.api.http import enforce_rate_limit, read_json
from feedback_agent.api.throttle import SlidingWindowLimiter
from feedback_agent.application.live_call import LiveFeedbackUseCase
from feedback_agent.application.offers import LiveOfferService
from feedback_agent.domain.enums import IsolationRoute, VoicePipelineMode


class LiveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: IsolationRoute
    pipeline: VoicePipelineMode


def live_router(
    live: LiveFeedbackUseCase, offers: LiveOfferService, offer_limit: SlidingWindowLimiter
) -> APIRouter:
    router = APIRouter()

    @router.post("/api/live/sessions")
    async def open_live(body: LiveBody, request: Request) -> dict[str, str]:
        enforce_rate_limit(request, offer_limit, "live")
        session_id = await live.open(body.route, body.pipeline)
        return {"session_id": session_id, "offer_path": "/api/webrtc/offer"}

    @router.post("/api/webrtc/offer")
    async def webrtc_offer(request: Request) -> dict[str, Any]:
        enforce_rate_limit(request, offer_limit, "offer")
        return await offers.offer(await read_json(request))

    @router.patch("/api/webrtc/offer")
    async def webrtc_patch(request: Request) -> dict[str, str]:
        await offers.patch(await read_json(request))
        return {"status": "ok"}

    return router
