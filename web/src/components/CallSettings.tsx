import { AudioLines, ChevronDown, Layers, Mic, Play } from "lucide-react";
import { useId, useState, type ReactNode } from "react";
import { labelRoute } from "../feedback";
import type { PipelineId, RouteId } from "../types";
import { Widget } from "./Widget";

type Mode = "demo" | "live";

function ChoiceGroup<T extends string>({ title, value, options, onChange }: {
  title: string;
  value: T;
  options: { id: T; label: string; icon?: ReactNode }[];
  onChange: (next: T) => void;
}) {
  return (
    <div className="seg-group">
      <span>{title}</span>
      <div className="seg" role="group" aria-label={title}>
        {options.map(({ id, label, icon }) => (
          <button type="button" key={id} aria-pressed={value === id} onClick={() => onChange(id)}>
            {icon}{label}
          </button>
        ))}
      </div>
    </div>
  );
}

export function CallSettings({ running, mode, route, pipeline, onMode, onRoute, onPipeline }: {
  running: boolean;
  mode: Mode;
  route: RouteId;
  pipeline: PipelineId;
  onMode: (mode: Mode) => void;
  onRoute: (route: RouteId) => void;
  onPipeline: (pipeline: PipelineId) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const settingsId = useId();
  return (
    <Widget className="studio-toolbar" bare>
      <fieldset className="call-settings" aria-label="Call settings" disabled={running}>
        <ChoiceGroup<Mode> title="Input mode" value={mode} onChange={onMode} options={[
          { id: "demo", label: "$0 Demo", icon: <Play size={14} /> },
          { id: "live", label: "Live Mic", icon: <Mic size={15} /> },
        ]} />
        <button type="button" className="settings-toggle" aria-expanded={expanded && !running}
          aria-controls={settingsId} onClick={() => setExpanded(!expanded)}>
          {pipeline === "modular" ? "Modular" : "OpenAI Realtime"} · {labelRoute(route)}
          <ChevronDown size={16} />
        </button>
        <div className="processing-options" id={settingsId}>
          <ChoiceGroup<PipelineId> title="Pipeline" value={pipeline} onChange={onPipeline} options={[
            { id: "modular", label: "Modular", icon: <Layers size={15} /> },
            { id: "realtime", label: "OpenAI Realtime", icon: <AudioLines size={15} /> },
          ]} />
          <ChoiceGroup<RouteId> title="Audio route" value={route} onChange={onRoute} options={[
            { id: "krisp_split_path", label: "Krisp Split Path" },
            { id: "krisp_isolation", label: "Krisp Isolation" },
            { id: "raw", label: "Raw Mic" },
          ]} />
        </div>
      </fieldset>
    </Widget>
  );
}
