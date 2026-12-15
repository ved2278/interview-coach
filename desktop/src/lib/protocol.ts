// Messages exchanged with the local backend over /ws. Mirrors backend/app/main.py.

export type SessionState = "idle" | "running" | "paused" | "stopped";
export type AnswerMode = "short" | "detailed" | "coding";
export type ControlAction = "start" | "pause" | "resume" | "stop";

export interface StateMessage {
  type: "state";
  state: SessionState;
  mode: AnswerMode;
  capturing: boolean;
  active_seconds: number;
}

export type ServerMessage =
  | StateMessage
  | { type: "pong" }
  | { type: "error"; message: string };

export type ClientMessage =
  | { type: "control"; action: ControlAction }
  | { type: "set_mode"; mode: AnswerMode }
  | { type: "get_state" }
  | { type: "ping" };

const STATES: readonly SessionState[] = ["idle", "running", "paused", "stopped"];
const MODES: readonly AnswerMode[] = ["short", "detailed", "coding"];

/** Parse and validate one frame from the backend; returns null for anything unexpected. */
export function parseServerMessage(raw: string): ServerMessage | null {
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return null;
  }
  if (typeof data !== "object" || data === null) return null;
  const msg = data as Record<string, unknown>;
  switch (msg.type) {
    case "pong":
      return { type: "pong" };
    case "error":
      return typeof msg.message === "string" ? { type: "error", message: msg.message } : null;
    case "state":
      if (
        STATES.includes(msg.state as SessionState) &&
        MODES.includes(msg.mode as AnswerMode) &&
        typeof msg.capturing === "boolean" &&
        typeof msg.active_seconds === "number"
      ) {
        return {
          type: "state",
          state: msg.state as SessionState,
          mode: msg.mode as AnswerMode,
          capturing: msg.capturing,
          active_seconds: msg.active_seconds,
        };
      }
      return null;
    default:
      return null;
  }
}

/** Which control buttons are valid in each state (same table as the backend). */
export function allowedActions(state: SessionState): ControlAction[] {
  switch (state) {
    case "idle":
    case "stopped":
      return ["start"];
    case "running":
      return ["pause", "stop"];
    case "paused":
      return ["resume", "stop"];
  }
}

/** What the single "toggle" shortcut should do from the current state. */
export function toggleAction(state: SessionState): ControlAction {
  switch (state) {
    case "running":
      return "pause";
    case "paused":
      return "resume";
    default:
      return "start";
  }
}

export function formatDuration(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const mm = String(m).padStart(2, "0");
  const ss = String(sec).padStart(2, "0");
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

/** Seconds to display: backend total plus local time since that total was sent, while running. */
export function displaySeconds(
  session: Pick<StateMessage, "active_seconds" | "capturing"> | null,
  receivedAt: number,
  now: number,
): number {
  if (!session) return 0;
  const extra = session.capturing ? Math.max(0, now - receivedAt) / 1000 : 0;
  return session.active_seconds + extra;
}
