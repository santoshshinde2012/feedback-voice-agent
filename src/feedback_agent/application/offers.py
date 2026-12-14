"""Accept a WebRTC offer. Pipecat and Krisp stay behind ports."""

from typing import Any

from feedback_agent.application.live_call import LiveFeedbackUseCase
from feedback_agent.domain.enums import IsolationRoute, VoicePipelineMode
from feedback_agent.domain.errors import OfferRejected
from feedback_agent.ports.media import LiveMediaRunner
from feedback_agent.ports.signaling import SignalingPort, StartCall


class LiveOfferService:
    def __init__(
        self,
        *,
        live: LiveFeedbackUseCase,
        signaling: SignalingPort,
        runner: LiveMediaRunner,
        default_route: IsolationRoute,
        default_pipeline: VoicePipelineMode,
    ) -> None:
        self._live = live
        self._signaling = signaling
        self._runner = runner
        self._default_route = default_route
        self._default_pipeline = default_pipeline
        # A session has exactly one media runner. Its peer ID arrives with the answer.
        self._active: dict[str, str | None] = {}

    async def offer(self, payload: dict[str, Any]) -> dict[str, Any]:
        _validate_offer(payload)
        request_data = _request_data(payload)
        session_id = str(request_data.get("session_id") or "")
        if payload.get("pc_id"):
            return await self._renegotiate(payload, session_id)
        opened = self._live.peek(session_id) if session_id else None
        if session_id and (opened is None or session_id in self._active):
            raise OfferRejected("Live session is unavailable. Start a new call.")
        route, pipeline = _resolve(
            request_data, opened, self._default_route, self._default_pipeline
        )
        if opened is None:
            session_id = await self._live.open(route, pipeline)
        else:
            self._live.assert_ready(route)

        self._active[session_id] = None
        started = False

        async def start(connection: object, data: object) -> None:
            # Only the validated offer determines what the media runner starts.
            nonlocal started
            if started or session_id not in self._active:
                return
            started = True
            try:
                await self._runner.run(connection, session_id, route, pipeline)
            finally:
                self._active.pop(session_id, None)

        try:
            answer = await self._answer(payload, start)
        except BaseException:
            self._active.pop(session_id, None)
            # The client can retry its reservation if negotiation failed before media.
            if opened is None or started:
                self._live.discard(session_id)
            raise
        self._live.discard(session_id)
        if session_id in self._active:
            self._active[session_id] = answer.get("pc_id")
        return {**answer, "session_id": session_id}

    async def _renegotiate(self, payload: dict[str, Any], session_id: str) -> dict[str, Any]:
        peer = payload["pc_id"]
        owner = next((sid for sid, pc in self._active.items() if pc == peer), None)
        if owner is None or (session_id and session_id != owner):
            raise OfferRejected("Unknown peer connection for this session.")

        async def no_new_call(connection: object, data: object) -> None:
            return

        answer = await self._answer(payload, no_new_call)
        # A transport restart can rotate the peer ID on the same running call.
        next_peer = answer.get("pc_id")
        if not next_peer or self._active.get(owner) != peer:
            raise OfferRejected("The peer connection has ended.")
        self._active[owner] = next_peer
        return {**answer, "session_id": owner}

    async def _answer(self, payload: dict[str, Any], start: StartCall) -> dict[str, Any]:
        try:
            return await self._signaling.offer(payload, start)
        except OfferRejected:
            raise
        except Exception as exc:
            raise OfferRejected("WebRTC offer was rejected.") from exc

    async def patch(self, payload: dict[str, Any]) -> None:
        peer = payload.get("pc_id")
        if not isinstance(peer, str) or not peer.strip():
            raise OfferRejected("pc_id is required.")
        # Restarting a transport can leave an old peer ID in the signaling adapter.
        if peer not in self._active.values():
            raise OfferRejected("Unknown peer connection for this session.")
        try:
            await self._signaling.patch(payload)
        except OfferRejected:
            raise
        except Exception as exc:
            raise OfferRejected("WebRTC patch was rejected.") from exc


def _validate_offer(payload: dict[str, Any]) -> None:
    """Reject a malformed offer before any session, peer connection or pipeline is created."""
    sdp = payload.get("sdp")
    if payload.get("type") != "offer" or not isinstance(sdp, str) or not sdp.strip():
        raise OfferRejected("A WebRTC offer needs type offer and a non-empty SDP.")


def _resolve(
    data: dict[str, Any],
    opened: tuple[IsolationRoute, VoicePipelineMode] | None,
    default_route: IsolationRoute,
    default_pipeline: VoicePipelineMode,
) -> tuple[IsolationRoute, VoicePipelineMode]:
    """Prefer an explicit offer field, then the session opened earlier, then config."""
    base_route, base_pipeline = opened if opened is not None else (default_route, default_pipeline)
    route_raw = data.get("route")
    pipeline_raw = data.get("pipeline")
    try:
        route = IsolationRoute(str(route_raw)) if route_raw else base_route
        pipeline = VoicePipelineMode(str(pipeline_raw)) if pipeline_raw else base_pipeline
    except ValueError as exc:
        raise OfferRejected("Unknown route or pipeline.") from exc
    return route, pipeline


def _request_data(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("request_data", payload.get("requestData", {}))
    if not isinstance(data, dict):
        return {}
    return dict(data)
