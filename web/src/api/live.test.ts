import { bindRemoteAudioPlayback } from "./live";

it("plays remote bot audio and removes the element when the call ends", () => {
  class FakeStream {
    tracks: MediaStreamTrack[];
    constructor(tracks: MediaStreamTrack[]) {
      this.tracks = tracks;
    }
    getTracks() {
      return this.tracks;
    }
  }
  vi.stubGlobal("MediaStream", FakeStream);
  const remote = { kind: "audio" } as MediaStreamTrack;
  const local = { kind: "audio" } as MediaStreamTrack;
  const playback = bindRemoteAudioPlayback(document.body);
  playback.onTrackStarted(remote, { local: false });
  playback.onTrackStarted(local, { local: true });
  const audio = document.querySelector("audio");
  expect(audio).not.toBeNull();
  expect(audio?.autoplay).toBe(true);
  expect(audio?.getAttribute("playsinline")).toBe("");
  expect(audio?.hidden).toBe(true);
  expect(document.querySelectorAll("audio")).toHaveLength(1);
  playback.stop();
  expect(document.querySelector("audio")).toBeNull();
  vi.unstubAllGlobals();
});

it("adds the agent's audio to the page body by default", () => {
  vi.stubGlobal("MediaStream", class {
    constructor(public tracks: MediaStreamTrack[]) {}
  });
  const playback = bindRemoteAudioPlayback();
  expect(() => playback.onTrackStarted({ kind: "audio" } as MediaStreamTrack, { local: false })).not.toThrow();
  expect(document.body.querySelectorAll("audio")).toHaveLength(1);
  playback.stop();
  expect(document.querySelector("audio")).toBeNull();
  vi.unstubAllGlobals();
});
