import { Copy } from "lucide-react";
import { copyText } from "../api/client";
import { reportMarkdown } from "../feedback";
import type { FeedbackRecord } from "../types";

export function CopyReportButton({ report, notify, label }: {
  report: FeedbackRecord | null;
  notify: (message: string) => void;
  label: string;
}) {
  async function copy() {
    if (!report) return;
    const copied = await copyText(reportMarkdown(report));
    notify(copied ? "Markdown copied" : "Could not copy Markdown. Check clipboard permissions.");
  }

  return (
    <button type="button" className="ghost" aria-label={label + " summary"} title="Copy Markdown summary"
      disabled={!report} onClick={() => void copy()}>
      <Copy size={14} /> {label}
    </button>
  );
}
