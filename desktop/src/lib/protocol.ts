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
export type Provider = "deepgram" | "groq" | "mistral" | "anthropic";
export const PROVIDERS: readonly Provider[] = ["deepgram", "groq", "mistral", "anthropic"];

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
  llm: EngineStatus[];
  devices: string[];
  audio_error: string | null;
  sources: SourcesConfig;
  /** Stream the meeting audio to Deepgram live (faster questions and a word-by-word caption). */
  live_stt: boolean;
  /** A live stream is running right now. */
  live_stt_active: boolean;
}

export interface TranscriptMessage {
  type: "transcript";
  source: SourceLabel;
  text: string;
  engine: string;
  at: number; // unix seconds
  duration: number;
}

export type Level = "mid" | "senior";

export interface Topic {
  id: string;
  name: string;
  count: number;
}

export interface QuestionMessage {
  type: "question";
  id: string;
  topic: string;
  topic_name: string;
  level: Level;
  text: string;
}

export interface ScoreResult {
  score: number;
  covered: string[];
  missed: string[];
  feedback: string;
  model_answer: string;
}

export interface ScoreMessage extends ScoreResult {
  type: "score";
  request_id: string;
  attempt_id: number;
  question_id: string | null;
  question: string;
  mode: AnswerMode;
  engine: string;
}

export interface AttemptSummary {
  id: number;
  at: number;
  topic: string;
  question: string;
  score: number;
  mode: AnswerMode;
  engine: string;
}

export interface TopicStat {
  topic: string;
  count: number;
  average: number;
}

export interface HistoryMessage {
  type: "history";
  attempts: AttemptSummary[];
  stats: TopicStat[];
}

/** Structured answer to a coding problem read from the screen. */
export interface CodeSolution {
  problem: string;
  language: string;
  extracted_code: string;
  code: string;
  steps: string[];
  time_complexity: string;
  space_complexity: string;
  examples: { input: string; output: string; explanation: string }[];
  edge_cases: string[];
}

/** One interviewer question detected in the meeting audio, and its answer once ready. */
export interface LiveCard {
  id: number;
  question: string;
  at: number; // unix seconds when detected
  status: "answering" | "ready" | "error";
  /** Where the question came from: meeting audio (default) or a screen selection. */
  source?: "meeting" | "screen";
  answer?: string;
  key_points?: string[];
  example?: string;
  engine?: string;
  error?: string;
  solution?: CodeSolution;
}

export interface LiveAnswerMessage {
  type: "live_answer";
  id: number;
  question: string;
  answer: string;
  key_points: string[];
  example: string;
  engine: string;
  solution?: CodeSolution;
}

export type ChatRole = "interviewer" | "user" | "assistant" | "screen" | "practice";

/** Practice details: on a practice question (id, topic…) or on your answer (answer_to). */
export interface PracticeMeta {
  id?: string;
  topic?: string;
  topic_name?: string;
  level?: string;
  answer_to?: number;
}

/** A practice answer's score, shown as a chat card. */
export interface ChatScore {
  score: number;
  covered: string[];
  missed: string[];
  feedback: string;
  model_answer: string;
}

export interface SessionSummary {
  id: number;
  started: number;
  updated: number;
  title: string;
  questions: number;
}

export interface SessionDetail {
  id: number;
  started: number;
  updated: number;
  title: string;
  messages: ChatMessage[];
  transcript: { at: number; source: string; text: string }[];
}
export type ChatStatus = "streaming" | "done" | "stopped" | "error";

/** One message in the interview conversation. */
export interface ChatMessage {
  id: number;
  role: ChatRole;
  text: string;
  at: number; // unix seconds
  reply_to?: number;
  status?: ChatStatus;
  engine?: string;
  ms?: number;
  error?: string;
  title?: string;
  solution?: CodeSolution;
  practice?: PracticeMeta;
  score?: ChatScore;
}

export type ServerMessage =
  | StateMessage
  | ({ type: "chat_message" } & ChatMessage)
  | { type: "chat_delta"; id: number; text: string }
  | {
      type: "chat_done";
      id: number;
      text: string;
      status: ChatStatus;
      engine: string;
      ms: number;
      solution?: CodeSolution;
      title?: string;
      score?: ChatScore;
    }
  | { type: "chat_error"; id: number; message: string; text: string }
  | { type: "sessions"; sessions: SessionSummary[]; current: number | null; practice: TopicStat[] }
  | ({ type: "session" } & SessionDetail)
  | { type: "profile"; resume: string; job: string }
  | { type: "caption"; source: SourceLabel; text: string }
  | { type: "chat_cleared" }
  | { type: "chat_history"; messages: ChatMessage[] }
  | { type: "live_question"; id: number; text: string; at: number; source?: "meeting" | "screen" }
  | LiveAnswerMessage
  | { type: "live_error"; id: number; message: string }
  | { type: "live_dismissed"; id: number }
  | { type: "screen_started"; kind: string }
  | { type: "screen_done" }
  | { type: "screen_cancelled" }
  | ConfigMessage
  | TranscriptMessage
  | { type: "topics"; topics: Topic[]; levels: Level[] }
  | QuestionMessage
  | { type: "scoring"; request_id: string }
  | ScoreMessage
  | { type: "score_error"; request_id: string; message: string }
  | HistoryMessage
  | { type: "level"; source: SourceLabel; db: number }
  | { type: "stt_error"; message: string }
  | { type: "warning"; message: string }
  | { type: "pong" }
  | { type: "error"; message: string };

export type ClientMessage =
  | { type: "control"; action: ControlAction }
  | { type: "solve_screen" }
  | { type: "analyze_screen" }
  | { type: "chat_send"; text: string }
  | { type: "chat_stop"; id: number }
  | { type: "chat_clear" }
  | { type: "chat_history" }
  | { type: "practice_next"; topic: string | null; level: Level | null }
  | { type: "practice_score"; id: number; answer: string }
  | { type: "session_list" }
  | { type: "session_get"; id: number }
  | { type: "session_delete"; id?: number }
  | { type: "get_profile" }
  | { type: "set_profile"; resume: string; job: string }
  | { type: "set_live_stt"; enabled: boolean }
  | { type: "ask_heard"; text: string }
  | { type: "set_mode"; mode: AnswerMode }
  | { type: "get_state" }
  | { type: "get_config" }
  | { type: "set_key"; provider: Provider; key: string }
  | { type: "delete_key"; provider: Provider }
  | { type: "set_sources"; sources: SourcesConfig }
  | { type: "get_topics" }
  | { type: "next_question"; topic: string | null; level: Level | null }
  | { type: "score_answer"; request_id: string; question_id: string | null; question?: string; answer: string }
  | { type: "get_history"; limit?: number }
  | { type: "delete_history"; id?: number }
  | { type: "ping" };

const LABELS: readonly SourceLabel[] = ["you", "meeting"];
const LEVELS: readonly Level[] = ["mid", "senior"];

const isStr = (v: unknown): v is string => typeof v === "string";
const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const strList = (v: unknown): string[] => (Array.isArray(v) ? v.filter(isStr) : []);

function isKeys(v: unknown): v is Record<Provider, boolean> {
  if (typeof v !== "object" || v === null) return false;
  return PROVIDERS.every((p) => typeof (v as Record<string, unknown>)[p] === "boolean");
}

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
      const sources = msg.sources as Record<string, unknown> | undefined;
      if (
        isKeys(msg.keys) &&
        Array.isArray(msg.engines) && Array.isArray(msg.devices) &&
        msg.devices.every((d) => typeof d === "string") &&
        sources && isSourceConfig(sources.you) && isSourceConfig(sources.meeting)
      ) {
        return {
          type: "config",
          keys: msg.keys,
          engines: (msg.engines as EngineStatus[]).filter((e) => e && typeof e.name === "string"),
          llm: Array.isArray(msg.llm) ? (msg.llm as EngineStatus[]).filter((e) => e && isStr(e.name)) : [],
          devices: msg.devices as string[],
          audio_error: typeof msg.audio_error === "string" ? msg.audio_error : null,
          sources: { you: sources.you, meeting: sources.meeting },
          live_stt: msg.live_stt !== false,
          live_stt_active: msg.live_stt_active === true,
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
    case "live_question":
      return isNum(msg.id) && isStr(msg.text) && isNum(msg.at)
        ? {
            type: "live_question",
            id: msg.id,
            text: msg.text,
            at: msg.at,
            ...(msg.source === "screen" ? { source: "screen" as const } : {}),
          }
        : null;
    case "live_answer":
      if (isNum(msg.id) && isStr(msg.question) && isStr(msg.answer) && isStr(msg.engine)) {
        return {
          type: "live_answer",
          id: msg.id,
          question: msg.question,
          answer: msg.answer,
          key_points: strList(msg.key_points),
          example: isStr(msg.example) ? msg.example : "",
          engine: msg.engine,
          ...(parseSolution(msg.solution) ? { solution: parseSolution(msg.solution) } : {}),
        };
      }
      return null;
    case "screen_started":
      return { type: "screen_started", kind: isStr(msg.kind) ? msg.kind : "region" };
    case "screen_done":
    case "screen_cancelled":
      return { type: msg.type };
    case "chat_message": {
      const m = parseChatMessage(msg);
      return m ? { type: "chat_message", ...m } : null;
    }
    case "chat_delta":
      return isNum(msg.id) && isStr(msg.text) ? { type: "chat_delta", id: msg.id, text: msg.text } : null;
    case "chat_done":
      if (isNum(msg.id) && isStr(msg.text) && isStatus(msg.status)) {
        const solution = parseSolution(msg.solution);
        return {
          type: "chat_done",
          id: msg.id,
          text: msg.text,
          status: msg.status,
          engine: isStr(msg.engine) ? msg.engine : "",
          ms: isNum(msg.ms) ? msg.ms : 0,
          ...(solution ? { solution } : {}),
          ...(isStr(msg.title) ? { title: msg.title } : {}),
          ...(parseScore(msg.score) ? { score: parseScore(msg.score) } : {}),
        };
      }
      return null;
    case "sessions":
      return Array.isArray(msg.sessions)
        ? {
            type: "sessions",
            sessions: (msg.sessions as SessionSummary[]).filter(
              (x) => x && isNum(x.id) && isNum(x.started) && isNum(x.updated) && isStr(x.title) && isNum(x.questions),
            ),
            current: isNum(msg.current) ? msg.current : null,
            practice: Array.isArray(msg.practice)
              ? (msg.practice as TopicStat[]).filter((st) => st && isStr(st.topic) && isNum(st.count) && isNum(st.average))
              : [],
          }
        : null;
    case "session":
      if (isNum(msg.id) && isNum(msg.started) && isNum(msg.updated) && isStr(msg.title) && Array.isArray(msg.messages)) {
        return {
          type: "session",
          id: msg.id,
          started: msg.started,
          updated: msg.updated,
          title: msg.title,
          messages: msg.messages.map(parseChatMessage).filter((m): m is ChatMessage => m !== null),
          transcript: Array.isArray(msg.transcript)
            ? (msg.transcript as { at: number; source: string; text: string }[]).filter(
                (t) => t && isNum(t.at) && isStr(t.source) && isStr(t.text),
              )
            : [],
        };
      }
      return null;
    case "caption":
      return (msg.source === "you" || msg.source === "meeting") && isStr(msg.text)
        ? { type: "caption", source: msg.source, text: msg.text }
        : null;
    case "profile":
      return isStr(msg.resume) && isStr(msg.job) ? { type: "profile", resume: msg.resume, job: msg.job } : null;
    case "chat_error":
      return isNum(msg.id) && isStr(msg.message)
        ? { type: "chat_error", id: msg.id, message: msg.message, text: isStr(msg.text) ? msg.text : "" }
        : null;
    case "chat_cleared":
      return { type: "chat_cleared" };
    case "chat_history":
      return Array.isArray(msg.messages)
        ? {
            type: "chat_history",
            messages: msg.messages.map(parseChatMessage).filter((m): m is ChatMessage => m !== null),
          }
        : null;
    case "live_error":
      return isNum(msg.id) && isStr(msg.message) ? { type: "live_error", id: msg.id, message: msg.message } : null;
    case "live_dismissed":
      return isNum(msg.id) ? { type: "live_dismissed", id: msg.id } : null;
    case "topics":
      if (Array.isArray(msg.topics)) {
        return {
          type: "topics",
          topics: (msg.topics as Topic[]).filter((t) => t && isStr(t.id) && isStr(t.name) && isNum(t.count)),
          levels: strList(msg.levels).filter((l): l is Level => LEVELS.includes(l as Level)),
        };
      }
      return null;
    case "question":
      if (isStr(msg.id) && isStr(msg.topic) && isStr(msg.topic_name) && isStr(msg.text) && LEVELS.includes(msg.level as Level)) {
        return { type: "question", id: msg.id, topic: msg.topic, topic_name: msg.topic_name, level: msg.level as Level, text: msg.text };
      }
      return null;
    case "scoring":
      return isStr(msg.request_id) ? { type: "scoring", request_id: msg.request_id } : null;
    case "score_error":
      return isStr(msg.request_id) && isStr(msg.message)
        ? { type: "score_error", request_id: msg.request_id, message: msg.message }
        : null;
    case "score":
      if (
        isStr(msg.request_id) && isNum(msg.attempt_id) && isNum(msg.score) && isStr(msg.question) &&
        isStr(msg.model_answer) && isStr(msg.engine) && MODES.includes(msg.mode as AnswerMode)
      ) {
        return {
          type: "score",
          request_id: msg.request_id,
          attempt_id: msg.attempt_id,
          question_id: isStr(msg.question_id) ? msg.question_id : null,
          question: msg.question,
          mode: msg.mode as AnswerMode,
          engine: msg.engine,
          score: Math.max(0, Math.min(10, Math.round(msg.score))),
          covered: strList(msg.covered),
          missed: strList(msg.missed),
          feedback: isStr(msg.feedback) ? msg.feedback : "",
          model_answer: msg.model_answer,
        };
      }
      return null;
    case "history":
      if (Array.isArray(msg.attempts) && Array.isArray(msg.stats)) {
        return {
          type: "history",
          attempts: (msg.attempts as AttemptSummary[]).filter((a) => a && isNum(a.id) && isNum(a.score) && isStr(a.question)),
          stats: (msg.stats as TopicStat[]).filter((st) => st && isStr(st.topic) && isNum(st.count) && isNum(st.average)),
        };
      }
      return null;
    default:
      return null;
  }
}

/** Split a model answer into prose and fenced code blocks for display. */
export function splitCode(text: string): { code: boolean; text: string }[] {
  const parts: { code: boolean; text: string }[] = [];
  const re = /```[a-zA-Z0-9_-]*\n?([\s\S]*?)```/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) parts.push({ code: false, text: text.slice(last, m.index).trim() });
    parts.push({ code: true, text: m[1].replace(/\n$/, "") });
    last = re.lastIndex;
  }
  if (last < text.length) parts.push({ code: false, text: text.slice(last).trim() });
  return parts.filter((p) => p.text.length > 0);
}

/** The candidate's spoken answer: "You" lines that started after the question appeared. */
export function answerFromTranscript(lines: TranscriptMessage[], sinceUnix: number): string {
  return lines
    .filter((l) => l.source === "you" && l.at >= sinceUnix - 1)
    .map((l) => l.text.trim())
    .filter(Boolean)
    .join(" ");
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

export const MAX_LIVE_CARDS = 10;

/** Apply one live message to the card list (newest first). */
export function applyLive(cards: LiveCard[], msg: ServerMessage): LiveCard[] {
  switch (msg.type) {
    case "live_question":
      if (cards.some((c) => c.id === msg.id)) return cards;
      const card: LiveCard = { id: msg.id, question: msg.text, at: msg.at, status: "answering" };
      if (msg.source) card.source = msg.source;
      return [card, ...cards].slice(
        0,
        MAX_LIVE_CARDS,
      );
    case "live_answer":
      return cards.map((c) =>
        c.id === msg.id
          ? {
              ...c,
              status: "ready" as const,
              question: msg.question || c.question,
              answer: msg.answer,
              key_points: msg.key_points,
              example: msg.example,
              engine: msg.engine,
              solution: msg.solution,
            }
          : c,
      );
    case "live_error":
      return cards.map((c) => (c.id === msg.id ? { ...c, status: "error" as const, error: msg.message } : c));
    case "live_dismissed":
      return cards.filter((c) => c.id !== msg.id);
    default:
      return cards;
  }
}

/** Validates the optional structured coding solution on a live answer. */
export function parseSolution(raw: unknown): CodeSolution | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const r = raw as Record<string, unknown>;
  const str = (v: unknown) => (typeof v === "string" ? v : "");
  const examples = Array.isArray(r.examples)
    ? r.examples
        .filter((e): e is Record<string, unknown> => !!e && typeof e === "object")
        .map((e) => ({ input: str(e.input), output: str(e.output), explanation: str(e.explanation) }))
        .filter((e) => e.input || e.output)
    : [];
  const sol: CodeSolution = {
    problem: str(r.problem),
    language: str(r.language),
    extracted_code: str(r.extracted_code),
    code: str(r.code),
    steps: strList(r.steps),
    time_complexity: str(r.time_complexity),
    space_complexity: str(r.space_complexity),
    examples,
    edge_cases: strList(r.edge_cases),
  };
  return sol.code || sol.steps.length || sol.problem ? sol : undefined;
}

const ROLES: readonly ChatRole[] = ["interviewer", "user", "assistant", "screen", "practice"];

export function parseScore(raw: unknown): ChatScore | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const r = raw as Record<string, unknown>;
  if (!isNum(r.score)) return undefined;
  return {
    score: r.score,
    covered: strList(r.covered),
    missed: strList(r.missed),
    feedback: isStr(r.feedback) ? r.feedback : "",
    model_answer: isStr(r.model_answer) ? r.model_answer : "",
  };
}

function parsePractice(raw: unknown): PracticeMeta | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const r = raw as Record<string, unknown>;
  const p: PracticeMeta = {};
  for (const k of ["id", "topic", "topic_name", "level"] as const) if (isStr(r[k])) p[k] = r[k] as string;
  if (isNum(r.answer_to)) p.answer_to = r.answer_to;
  return Object.keys(p).length ? p : undefined;
}
const STATUSES: readonly ChatStatus[] = ["streaming", "done", "stopped", "error"];
const isStatus = (v: unknown): v is ChatStatus => STATUSES.includes(v as ChatStatus);

/** Validates one chat message from the backend (also used for history). */
export function parseChatMessage(raw: unknown): ChatMessage | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  if (!isNum(r.id) || !isStr(r.text) || !isNum(r.at) || !ROLES.includes(r.role as ChatRole)) return null;
  const m: ChatMessage = { id: r.id, role: r.role as ChatRole, text: r.text, at: r.at };
  if (isNum(r.reply_to)) m.reply_to = r.reply_to;
  if (isStatus(r.status)) m.status = r.status;
  if (isStr(r.engine) && r.engine) m.engine = r.engine;
  if (isStr(r.error)) m.error = r.error;
  if (isStr(r.title)) m.title = r.title;
  const solution = parseSolution(r.solution);
  if (solution) m.solution = solution;
  const practice = parsePractice(r.practice);
  if (practice) m.practice = practice;
  const score = parseScore(r.score);
  if (score) m.score = score;
  return m;
}

export const MAX_CHAT_MESSAGES = 400;

/** Apply one chat event to the conversation (oldest first). */
export function applyChat(messages: ChatMessage[], msg: ServerMessage): ChatMessage[] {
  const patch = (id: number, f: (m: ChatMessage) => ChatMessage) =>
    messages.map((m) => (m.id === id ? f(m) : m));
  switch (msg.type) {
    case "chat_message": {
      if (messages.some((m) => m.id === msg.id)) return messages;
      const { type: _type, ...m } = msg;
      return [...messages, m].slice(-MAX_CHAT_MESSAGES);
    }
    case "chat_delta":
      return patch(msg.id, (m) => ({ ...m, text: m.text + msg.text }));
    case "chat_done": {
      let out = patch(msg.id, (m) => ({
        ...m,
        text: msg.text,
        status: msg.status,
        engine: msg.engine,
        ms: msg.ms,
        ...(msg.solution ? { solution: msg.solution } : {}),
        ...(msg.score ? { score: msg.score } : {}),
      }));
      if (msg.title) {
        const answer = out.find((m) => m.id === msg.id);
        if (answer?.reply_to !== undefined) out = out.map((m) => (m.id === answer.reply_to ? { ...m, title: msg.title } : m));
      }
      return out;
    }
    case "chat_error":
      return patch(msg.id, (m) => ({ ...m, status: "error", error: msg.message, text: msg.text || m.text }));
    case "chat_cleared":
      return [];
    case "chat_history":
      return msg.messages.slice(-MAX_CHAT_MESSAGES);
    default:
      return messages;
  }
}

/** What the meeting audio is saying now: live words if fresh, else the last sentence heard. */
export function captionText(
  interim: { text: string; at: number } | null,
  lines: TranscriptMessage[],
  nowUnix: number,
): string {
  const heard = liveCaption(lines, nowUnix);
  if (!interim || nowUnix - interim.at > 6) return heard;
  // A final sentence that arrived after the interim words replaces them.
  const last = lines.length ? lines[lines.length - 1] : null;
  if (last && last.source === "meeting" && last.at + last.duration >= interim.at - 0.5 && last.text.startsWith(interim.text.slice(0, 12)))
    return heard;
  return interim.text;
}

/** The newest meeting sentence heard in the last few seconds, for the live caption. */
export function liveCaption(lines: TranscriptMessage[], nowUnix: number, maxAgeS = 12): string {
  for (let i = lines.length - 1; i >= 0; i--) {
    const l = lines[i];
    if (l.source === "meeting") return nowUnix - l.at <= maxAgeS ? l.text : "";
  }
  return "";
}

/** The latest practice question, and whether it has been scored yet. */
export function pendingPractice(messages: ChatMessage[]): ChatMessage | null {
  for (let i = messages.length - 1; i >= 0; i--) {
    const m = messages[i];
    if (m.role === "practice") return messages.some((x) => x.practice?.answer_to === m.id) ? null : m;
  }
  return null;
}
