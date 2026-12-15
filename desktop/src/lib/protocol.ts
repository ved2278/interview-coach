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

export type SourceLabel = "you" | "meeting";
export type Provider = "deepgram" | "groq";

export interface SourceConfig {
  enabled: boolean;
  device: string | null;
}
export type SourcesConfig = Record<SourceLabel, SourceConfig>;

export interface EngineStatus {
  name: string;
  configured: boolean;
  cooling_down_s: number;
  last_error: string | null;
}

export interface ConfigMessage {
  type: "config";
  keys: Record<Provider, boolean>;
  engines: EngineStatus[];
  devices: string[];
  audio_error: string | null;
  sources: SourcesConfig;
}

export interface TranscriptMessage {
  type: "transcript";
  source: SourceLabel;
  text: string;
  engine: string;
  at: number; // unix seconds
  duration: number;
}

export type ServerMessage =
  | StateMessage
  | ConfigMessage
  | TranscriptMessage
  | { type: "level"; source: SourceLabel; db: number }
  | { type: "stt_error"; message: string }
  | { type: "warning"; message: string }
  | { type: "pong" }
  | { type: "error"; message: string };

export type ClientMessage =
  | { type: "control"; action: ControlAction }
  | { type: "set_mode"; mode: AnswerMode }
  | { type: "get_state" }
  | { type: "get_config" }
  | { type: "set_key"; provider: Provider; key: string }
  | { type: "delete_key"; provider: Provider }
  | { type: "set_sources"; sources: SourcesConfig }
  | { type: "ping" };

const LABELS: readonly SourceLabel[] = ["you", "meeting"];

function isSourceConfig(v: unknown): v is SourceConfig {
  if (typeof v !== "object" || v === null) return false;
  const o = v as Record<string, unknown>;
  return typeof o.enabled === "boolean" && (o.device === null || typeof o.device === "string");
}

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
    case "stt_error":
    case "warning":
      return typeof msg.message === "string" ? { type: msg.type, message: msg.message } : null;
    case "level":
      return LABELS.includes(msg.source as SourceLabel) && typeof msg.db === "number"
        ? { type: "level", source: msg.source as SourceLabel, db: msg.db }
        : null;
    case "transcript":
      if (
        LABELS.includes(msg.source as SourceLabel) &&
        typeof msg.text === "string" &&
        typeof msg.engine === "string" &&
        typeof msg.at === "number" &&
        typeof msg.duration === "number"
      ) {
        return {
          type: "transcript",
          source: msg.source as SourceLabel,
          text: msg.text,
          engine: msg.engine,
          at: msg.at,
          duration: msg.duration,
        };
      }
      return null;
    case "config": {
      const keys = msg.keys as Record<string, unknown> | undefined;
      const sources = msg.sources as Record<string, unknown> | undefined;
      if (
        keys && typeof keys.deepgram === "boolean" && typeof keys.groq === "boolean" &&
        Array.isArray(msg.engines) && Array.isArray(msg.devices) &&
        msg.devices.every((d) => typeof d === "string") &&
        sources && isSourceConfig(sources.you) && isSourceConfig(sources.meeting)
      ) {
        return {
          type: "config",
          keys: { deepgram: keys.deepgram, groq: keys.groq },
          engines: (msg.engines as EngineStatus[]).filter((e) => e && typeof e.name === "string"),
          devices: msg.devices as string[],
          audio_error: typeof msg.audio_error === "string" ? msg.audio_error : null,
          sources: { you: sources.you, meeting: sources.meeting },
        };
      }
      return null;
    }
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

/** dBFS -> 0..1 for a level meter (-60 dB = empty, -10 dB = full). */
export function levelFraction(db: number): number {
  return Math.min(1, Math.max(0, (db + 60) / 50));
}

export function clockTime(unixSeconds: number): string {
  const d = new Date(unixSeconds * 1000);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}:${String(
    d.getSeconds(),
  ).padStart(2, "0")}`;
}
