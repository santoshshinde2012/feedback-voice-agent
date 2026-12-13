"""Accept a WebRTC offer. Pipecat and Krisp stay behind ports."""

from typing import Any

from feedback_agent.application.live_call import LiveFeedbackUseCase
from feedback_agent.domain.enums import IsolationRoute, VoicePipelineMode
from feedback_agent.domain.errors import OfferRejected
from feedback_agent.ports.media import LiveMediaRunner
from feedback_agent.ports.signaling import SignalingPort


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

    async def offer(self, payload: dict[str, Any]) -> dict[str, Any]:
        _validate_offer(payload)
        request_data = _request_data(payload)
        session_id = str(request_data.get("session_id") or "")
        opened = self._live.peek(session_id) if session_id else None
        route, pipeline = _resolve(
            request_data,
            opened,
            self._default_route,
            self._default_pipeline,
        )
        self._live.assert_ready(route)
        if opened is None:
            session_id = await self._live.open(route, pipeline)
        request_data["session_id"] = session_id
        request_data["route"] = route.value
        request_data["pipeline"] = pipeline.value
        _write_request_data(payload, request_data)
        chosen_id = session_id

        async def start(connection: object, data: object) -> None:
            info = data if isinstance(data, dict) else {}
            chosen_route, chosen_pipeline = _chosen(info, route, pipeline)
            await self._runner.run(
                connection,
                str(info.get("session_id") or chosen_id),
                chosen_route,
                chosen_pipeline,
            )

        try:
            answer = await self._signaling.offer(payload, start)
        except OfferRejected:
            raise
        except Exception as exc:
            raise OfferRejected("WebRTC offer was rejected.") from exc
        answer["session_id"] = chosen_id
        return answer

    async def patch(self, payload: dict[str, Any]) -> None:
        if "pc_id" not in payload:
            raise OfferRejected("pc_id is required.")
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


def _chosen(
    info: dict[str, Any],
    route: IsolationRoute,
    pipeline: VoicePipelineMode,
) -> tuple[IsolationRoute, VoicePipelineMode]:
    try:
        return (
            IsolationRoute(str(info.get("route", route.value))),
            VoicePipelineMode(str(info.get("pipeline", pipeline.value))),
        )
    except ValueError:
        return route, pipeline


def _request_data(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("request_data", payload.get("requestData", {}))
    if not isinstance(data, dict):
        return {}
    return dict(data)


def _write_request_data(payload: dict[str, Any], data: dict[str, Any]) -> None:
    if "requestData" in payload and "request_data" not in payload:
        payload["requestData"] = data
    else:
        payload["request_data"] = data
