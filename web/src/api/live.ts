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

interface LiveCallInput {
  sessionId: string;
  route: string;
  pipeline: string;
  onUserText: (text: string) => void;
  onBotText: (text: string) => void;
  onState: (state: "connected" | "disconnected" | "error") => void;
}

export async function startLiveCall(input: LiveCallInput, signal?: AbortSignal): Promise<LiveCall> {
  const { PipecatClient } = await import("@pipecat-ai/client-js");
  const { SmallWebRTCTransport } = await import("@pipecat-ai/small-webrtc-transport");
  signal?.throwIfAborted();
  const playback = bindRemoteAudioPlayback();
  let connected = false;
  let closed = false;
  let micError: Error | undefined;

  // Close playback before the transport. Its disconnect can emit callbacks synchronously.
  function release() {
    closed = true;
    signal?.removeEventListener("abort", cancel);
    playback.stop();
  }

  async function disconnect() {
    if (closed) return;
    release();
    try {
      await client.disconnect();
    } catch (error) {
      client.tracks().local.audio?.stop();
      throw error;
    }
  }

  function cancel() {
    void disconnect().catch(() => undefined);
  }

  const client = new PipecatClient({
    transport: new SmallWebRTCTransport(),
    enableMic: true,
    enableCam: false,
    callbacks: {
      onConnected: () => {
        if (!closed) input.onState("connected");
      },
      onDisconnected: () => {
        if (closed) return;
        release();
        if (connected) input.onState("disconnected");
      },
      onTrackStarted: (track, participant) => {
        // A pending permission prompt can resolve after the Studio has gone away.
        if (closed && participant?.local) track.stop();
        else if (!closed) playback.onTrackStarted(track, participant);
      },
      onTrackStopped: playback.onTrackStopped,
      onUserTranscript: (data: { text?: string; final?: boolean }) => {
        if (!closed && data.final !== false && data.text) input.onUserText(data.text);
      },
      onBotTranscript: (data: { text?: string }) => {
        if (!closed && data.text) input.onBotText(data.text);
      },
      onDeviceError: (error) => {
        // Pipecat can still join a call without a microphone.
        if (closed || connected || !error.devices.includes("mic")) return;
        micError = new Error(
          error.type === "permissions" ? "Microphone permission denied." : "The microphone is unavailable.",
        );
        cancel();
      },
      onError: () => {
        if (!closed) input.onState("error");
      },
    },
  });
  signal?.addEventListener("abort", cancel, { once: true });
  try {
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
    if (closed) throw new Error("The call ended before it connected.");
    connected = true;
  } catch (error) {
    if (client.state === "disconnecting" || client.state === "disconnected") release();
    else cancel();
    throw micError ?? error;
  }
  return { disconnect, setMicEnabled: (enabled) => client.enableMic(enabled) };
}
