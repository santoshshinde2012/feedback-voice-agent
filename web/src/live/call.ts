/** Browser half of the Pipecat SmallWebRTC call. Loaded only when a live call starts. */

export interface LiveCall {
  disconnect: () => Promise<void>;
  setMicEnabled: (enabled: boolean) => void;
}

export async function startLiveCall(input: {
  sessionId: string;
  route: string;
  pipeline: string;
  onUserText: (text: string) => void;
  onBotText: (text: string) => void;
  onState: (state: string) => void;
}): Promise<LiveCall> {
  const { PipecatClient } = await import("@pipecat-ai/client-js");
  const { SmallWebRTCTransport } = await import("@pipecat-ai/small-webrtc-transport");
  const client = new PipecatClient({
    transport: new SmallWebRTCTransport(),
    enableMic: true,
    enableCam: false,
    callbacks: {
      onConnected: () => input.onState("connected"),
      onDisconnected: () => input.onState("disconnected"),
      onUserTranscript: (data: { text?: string; final?: boolean }) => {
        if (data.final === false || !data.text) return;
        input.onUserText(data.text);
      },
      onBotTranscript: (data: { text?: string }) => {
        if (data.text) input.onBotText(data.text);
      },
      onError: () => input.onState("error"),
    },
  });
  await client.connect({
    webrtcRequestParams: {
      endpoint: "/api/webrtc/offer",
      requestData: {
        session_id: input.sessionId,
        route: input.route,
        pipeline: input.pipeline,
      },
    },
  });
  return {
    disconnect: async () => {
      await client.disconnect();
    },
    setMicEnabled: (enabled: boolean) => {
      const toggle = client as { enableMic?: (on: boolean) => void };
      toggle.enableMic?.(enabled);
    },
  };
}
