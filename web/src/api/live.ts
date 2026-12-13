/** Browser half of the Pipecat SmallWebRTC call. Loaded only when a live call starts. */

export interface LiveCall {
  disconnect: () => Promise<void>;
  setMicEnabled: (enabled: boolean) => void;
}

export interface RemotePlayback {
  onTrackStarted: (track: MediaStreamTrack, participant?: { local?: boolean }) => void;
  onTrackStopped: (track: MediaStreamTrack) => void;
  stop: () => void;
}

export function bindRemoteAudioPlayback(root?: Node): RemotePlayback {
  // A document accepts only one child element, so the agent's audio goes in the body.
  const parent = root ?? document.body;
  const elements = new Map<MediaStreamTrack, HTMLAudioElement>();

  function onTrackStarted(track: MediaStreamTrack, participant?: { local?: boolean }) {
    if (track.kind !== "audio" || participant?.local || elements.has(track)) return;
    const audio = document.createElement("audio");
    audio.autoplay = true;
    audio.setAttribute("playsinline", "");
    (audio as HTMLAudioElement & { playsInline: boolean }).playsInline = true;
    audio.hidden = true;
    const stream = new MediaStream([track]);
    audio.srcObject = stream;
    parent.appendChild(audio);
    elements.set(track, audio);
    try {
      void Promise.resolve(audio.play()).catch(() => undefined);
    } catch {
      // Some environments report autoplay failure by throwing instead of a rejected promise.
    }
  }

  function release(track: MediaStreamTrack) {
    const audio = elements.get(track);
    if (!audio) return;
    audio.pause();
    audio.srcObject = null;
    audio.remove();
    elements.delete(track);
  }

  return {
    onTrackStarted,
    onTrackStopped: release,
    stop() {
      for (const track of [...elements.keys()]) release(track);
    },
  };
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
  const playback = bindRemoteAudioPlayback();
  const client = new PipecatClient({
    transport: new SmallWebRTCTransport(),
    enableMic: true,
    enableCam: false,
    callbacks: {
      onConnected: () => input.onState("connected"),
      onDisconnected: () => input.onState("disconnected"),
      onTrackStarted: playback.onTrackStarted,
      onTrackStopped: playback.onTrackStopped,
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
      playback.stop();
      await client.disconnect();
    },
    setMicEnabled: (enabled: boolean) => {
      const toggle = client as { enableMic?: (on: boolean) => void };
      toggle.enableMic?.(enabled);
    },
  };
}
