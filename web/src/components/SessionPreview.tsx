import { Play, Route } from "lucide-react";
import { labelRoute } from "../feedback";
import type { RouteId, ScenarioId } from "../types";
import { Widget } from "./Widget";

const routeNotes: Record<RouteId, string> = {
  raw: "Background voices can interrupt the agent and appear in the transcript.",
  krisp_isolation: "Filtering both paths reduces background speech but can cut off short answers.",
  krisp_split_path: "Filtering helps prevent interruptions. The speech model still hears short answers and background voices.",
};

// Illustrative only. The Studio never samples the microphone for this preview.
function Signal({ cleaned }: { cleaned: boolean }) {
  const speech = [3, 8, 19, 13, 24, 16, 8, 5, 2, 2, 4, 13, 21, 17, 7, 3, 2, 2, 2, 2];
  return (
    <svg className="signal" viewBox="0 0 240 32" preserveAspectRatio="none" aria-hidden="true">
      {Array.from({ length: 60 }, (_, i) => {
        const voice = speech[i % speech.length] * [0.82, 1.14, 0.7][Math.floor(i / speech.length)];
        const height = cleaned ? Math.max(2, voice) : Math.min(30, voice + (i * 7) % 11);
        return <rect key={i} x={i * 4 + 1} y={16 - height / 2} width="2.4" height={height} rx="1.2" fill="currentColor" />;
      })}
    </svg>
  );
}

function Listener({ label, cleaned }: { label: string; cleaned: boolean }) {
  return (
    <div className={cleaned ? "listener clean" : "listener"}>
      <dt>{label}</dt>
      <dd>{cleaned ? "Cleaned audio" : "Original audio"}</dd>
      <Signal cleaned={cleaned} />
    </div>
  );
}

export function RoutePreview({ route }: { route: RouteId }) {
  return (
    <Widget className="route-preview" icon={<Route size={18} />} title="Audio routing"
      actions={<span className="tag tag-info">{labelRoute(route)}</span>}>
      <dl className="listeners">
        <Listener label="Turn detection" cleaned={route !== "raw"} />
        <Listener label="Speech model" cleaned={route === "krisp_isolation"} />
      </dl>
      <p aria-live="polite">{routeNotes[route]}</p>
    </Widget>
  );
}

export const scenarios = {
  noisy_cafe: { title: "Noisy Café", description: "Trouble signing in" },
  open_office: { title: "Open Office", description: "An export request" },
  quiet_checkout: { title: "Quiet Checkout", description: "A quick rating" },
} satisfies Record<ScenarioId, { title: string; description: string }>;

function Scene({ id }: { id: ScenarioId }) {
  return (
    <svg viewBox="0 0 72 64" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="36" cy="32" r="29" fill="currentColor" opacity=".09" stroke="none" />
      <path d="M8 52h56" opacity=".55" />
      {id === "noisy_cafe" ? (
        <>
          <path d="M46 29h6a6 6 0 0 1 0 12h-7" strokeWidth="3" />
          <path d="M16 26h32v8a15 15 0 0 1-15 15h-2a15 15 0 0 1-15-15Z" fill="var(--surface)" />
          <path d="M18 33h28c0 9-6 15-14 15S18 42 18 33" fill="currentColor" stroke="none" opacity=".32" />
          <path d="M12 49h41M24 21c4-4-4-5 0-10m9 10c5-5-4-7 0-13m9 13c4-4-4-5 0-10" />
          <path d="M55 15v7m-3.5-3.5h7" opacity=".65" />
        </>
      ) : id === "open_office" ? (
        <>
          <path d="M12 52V24h18v28m13 0V29h16v23" fill="currentColor" fillOpacity=".18" />
          <path d="M23 52V12h23v40Z" fill="var(--surface)" />
          <path d="M28 19h3m6 0h3m-12 7h3m6 0h3m-12 7h3m6 0h3M17 31v2m0 6v2m35-6v2m0 6v2" />
          <path d="M30 52V40h9v12" fill="currentColor" fillOpacity=".25" />
          <path d="M53 13v7m-3.5-3.5h7" opacity=".65" />
        </>
      ) : (
        <>
          <path d="M18 22h35l4 30H14Z" fill="var(--surface)" />
          <path d="M46 22h7l4 30h-7Z" fill="currentColor" fillOpacity=".25" />
          <path d="M24 26v-9a8 8 0 0 1 16 0v9m-14 11 5 5 9-10" strokeWidth="2.5" />
          <path d="M57 10v8m-4-4h8M9 25v6m-3-3h6" opacity=".65" />
        </>
      )}
    </svg>
  );
}

export function DemoScenarios({ onPlay, disabled }: { onPlay: (id: ScenarioId) => void; disabled: boolean }) {
  return (
    <div className="demo-scenarios" role="group" aria-label="Guided demo scenarios">
      <h2>Play a demo scenario</h2>
      <div className="scenarios">
        {(Object.keys(scenarios) as ScenarioId[]).map((id) => (
          <div key={id} className={"scenario " + id}>
            <Scene id={id} />
            <div>
              <button type="button" disabled={disabled} aria-describedby={id} onClick={() => onPlay(id)}>
                {scenarios[id].title}
              </button>
              <p id={id}>{scenarios[id].description}</p>
            </div>
            <Play className="scenario-play" size={16} />
          </div>
        ))}
      </div>
    </div>
  );
}
