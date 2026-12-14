"""Pipecat SmallWebRTC signaling answers an offer and then closes."""

import asyncio

from aiortc import RTCConfiguration, RTCPeerConnection

from feedback_agent.adapters.pipecat_runtime.signaling import WebRTCSignaling


async def test_offer_returns_an_answer_and_closes() -> None:
    caller = RTCPeerConnection(RTCConfiguration(iceServers=[]))
    caller.addTransceiver("audio", direction="sendrecv")
    offer = await caller.createOffer()
    await caller.setLocalDescription(offer)
    signaling = WebRTCSignaling(ice_server_urls=())
    seen: list[str] = []

    async def start(connection: object, data: object) -> None:
        del data
        seen.append(type(connection).__name__)

    description = caller.localDescription
    assert description is not None
    try:
        answer = await asyncio.wait_for(
            signaling.offer({"sdp": description.sdp, "type": description.type}, start),
            timeout=8,
        )
        await asyncio.sleep(0)
    finally:
        await signaling.close()
        await caller.close()
    assert isinstance(answer.get("sdp"), str) and answer["sdp"]
    assert answer.get("type") == "answer"
    assert seen
