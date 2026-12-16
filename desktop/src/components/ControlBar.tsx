import { allowedActions, formatDuration, type ControlAction, type SessionState } from "../lib/protocol";

const LABELS: Record<ControlAction, string> = {
  start: "Start Interview",
  pause: "Pause",
  resume: "Resume",
  stop: "Stop",
};

const ORDER: ControlAction[] = ["start", "pause", "resume", "stop"];

interface Props {
  state: SessionState | null;
  activeSeconds: number;
  connected: boolean;
  onAction: (action: ControlAction) => void;
}

export function ControlBar({ state, activeSeconds, connected, onAction }: Props) {
  const allowed = state && connected ? allowedActions(state) : [];
  const capturing = state === "running";
  return (
    <div className="flex items-center gap-2">
      <span
        role="status"
        aria-label={capturing ? "Capturing" : "Not capturing"}
        className={`inline-block h-2.5 w-2.5 rounded-full ${
          capturing ? "animate-pulse bg-red-500" : "bg-neutral-400"
        }`}
      />
      <span className="w-14 font-mono text-xs tabular-nums text-neutral-500">
        {formatDuration(activeSeconds)}
      </span>
      <div className="ml-auto flex gap-1">
        {ORDER.filter((a) => a !== "resume" || state === "paused")
          .filter((a) => a !== "pause" || state !== "paused")
          .map((action) => (
            <button
              key={action}
              type="button"
              disabled={!allowed.includes(action)}
              onClick={() => onAction(action)}
              className={`rounded-md px-2.5 py-1 text-xs font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${
                action === "stop"
                  ? "bg-neutral-200 text-neutral-900 hover:bg-neutral-300 dark:bg-neutral-700 dark:text-neutral-100"
                  : "bg-blue-600 text-white hover:bg-blue-700"
              }`}
            >
              {LABELS[action]}
            </button>
          ))}
      </div>
    </div>
  );
}
