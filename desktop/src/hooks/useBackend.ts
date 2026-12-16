import { useCallback, useEffect, useRef, useState } from "react";
import { BackendClient, type ConnectionStatus } from "../lib/client";
import { getBackendEndpoint, setCaptureIndicator } from "../lib/platform";
import { applyChat, applyLive } from "../lib/protocol";
import type {
  AnswerMode,
  ConfigMessage,
  HistoryMessage,
  Level,
  LiveCard,
  ChatMessage,
  ServerMessage,
  SessionDetail,
  QuestionMessage,
  ScoreMessage,
  Topic,
  ControlAction,
  Provider,
  SourceLabel,
  SourcesConfig,
  StateMessage,
  TranscriptMessage,
} from "../lib/protocol";

export const MAX_LINES = 500;

export interface Notice {
  kind: "error" | "warning";
  text: string;
}

export interface PracticeView {
  topics: Topic[];
  question: QuestionMessage | null;
  /** Unix seconds when the current question appeared (answer lines start after it). */
  questionAt: number;
  scoringId: string | null;
  score: ScoreMessage | null;
  scoreError: string | null;
  history: HistoryMessage | null;
}

export interface BackendView {
  status: ConnectionStatus | "unavailable";
  session: StateMessage | null;
  receivedAt: number;
  config: ConfigMessage | null;
  lines: TranscriptMessage[];
  levels: Record<SourceLabel, number>;
  notice: Notice | null;
  dismissNotice: () => void;
  clearTranscript: () => void;
  control: (action: ControlAction) => void;
  setMode: (mode: AnswerMode) => void;
  saveKey: (provider: Provider, key: string) => void;
  deleteKey: (provider: Provider) => void;
  setSources: (sources: SourcesConfig) => void;
  practice: PracticeView;
  /** Interviewer questions detected in meeting audio, newest first. */
  live: LiveCard[];
  nextQuestion: (topic: string | null, level: Level | null) => void;
  scoreAnswer: (answer: string) => void;
  loadHistory: () => void;
  deleteHistory: (id?: number) => void;
  /** Select a screen area; its question is answered in the lower pane. */
  solveScreen: () => void;
  /** One click: analyze the window you were working in. */
  analyzeScreen: () => void;
  /** A screen capture/analysis is in progress. */
  analyzing: boolean;
  /** The interview conversation, oldest first. */
  chat: ChatMessage[];
  sendChat: (text: string) => void;
  practiceNext: (topic: string | null, level: Level | null) => void;
  practiceScore: (practiceId: number, answer: string) => void;
  sessions: Extract<ServerMessage, { type: "sessions" }> | null;
  openSession: SessionDetail | null;
  loadSessions: () => void;
  showSession: (id: number | null) => void;
  deleteSession: (id?: number) => void;
  profile: { resume: string; job: string } | null;
  loadProfile: () => void;
  saveProfile: (resume: string, job: string) => void;
  /** Live words from the meeting audio (Deepgram streaming), with when they arrived. */
  interim: { text: string; at: number } | null;
  askHeard: (text: string) => void;
  setLiveStt: (enabled: boolean) => void;
  stopAnswer: (answerId: number) => void;
  clearChat: () => void;
}

/** Keep the newest MAX_LINES, ordered by when the speech started. */
export function appendLine(lines: TranscriptMessage[], line: TranscriptMessage): TranscriptMessage[] {
  const next = [...lines, line].sort((a, b) => a.at - b.at);
  return next.length > MAX_LINES ? next.slice(next.length - MAX_LINES) : next;
}

const SILENT = { you: -120, meeting: -120 };

export function useBackend(initialSources: SourcesConfig): BackendView {
  const [status, setStatus] = useState<BackendView["status"]>("connecting");
  const [session, setSession] = useState<StateMessage | null>(null);
  const [receivedAt, setReceivedAt] = useState(0);
  const [config, setConfig] = useState<ConfigMessage | null>(null);
  const [lines, setLines] = useState<TranscriptMessage[]>([]);
  const [levels, setLevels] = useState<Record<SourceLabel, number>>(SILENT);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [practice, setPractice] = useState<PracticeView>({
    topics: [],
    question: null,
    questionAt: 0,
    scoringId: null,
    score: null,
    scoreError: null,
    history: null,
  });
  const [live, setLive] = useState<LiveCard[]>([]);
  const [analyzing, setAnalyzing] = useState(false);
  const [chat, setChat] = useState<ChatMessage[]>([]);
  const [sessions, setSessions] = useState<Extract<ServerMessage, { type: "sessions" }> | null>(null);
  const [openSession, setOpenSession] = useState<SessionDetail | null>(null);
  const [profile, setProfile] = useState<{ resume: string; job: string } | null>(null);
  const [interim, setInterim] = useState<{ text: string; at: number } | null>(null);
  const practiceRef = useRef(practice);
  practiceRef.current = practice;
  const clientRef = useRef<BackendClient | null>(null);
  const sourcesRef = useRef(initialSources);

  useEffect(() => {
    let cancelled = false;
    getBackendEndpoint()
      .then((endpoint) => {
        if (cancelled) return;
        const client = new BackendClient(endpoint, {
          onStatus: (s) => {
            setStatus(s);
            if (s !== "open") setAnalyzing(false); // a dropped connection ends any capture
            if (s === "open") {
              // Push this window's audio-source choice, then read keys/devices.
              client.send({ type: "set_sources", sources: sourcesRef.current });
              client.send({ type: "get_topics" });
              client.send({ type: "chat_history" }); // pick up the conversation after a reconnect
            }
          },
          onMessage: (msg) => {
            switch (msg.type) {
              case "state":
                setSession(msg);
                setReceivedAt(performance.now());
                if (!msg.capturing) setLevels(SILENT);
                break;
              case "config":
                setConfig(msg);
                break;
              case "transcript":
                setLines((prev) => appendLine(prev, msg));
                break;
              case "level":
                setLevels((prev) => (prev[msg.source] === msg.db ? prev : { ...prev, [msg.source]: msg.db }));
                break;
              case "error":
              case "stt_error":
                setNotice({ kind: "error", text: msg.message });
                break;
              case "warning":
                setNotice({ kind: "warning", text: msg.message });
                break;
              case "live_question":
              case "live_answer":
              case "live_error":
              case "live_dismissed":
                setLive((cards) => applyLive(cards, msg));
                break;
              case "chat_message":
              case "chat_delta":
              case "chat_done":
              case "chat_error":
              case "chat_cleared":
              case "chat_history":
                setChat((messages) => applyChat(messages, msg));
                break;
              case "sessions":
                setSessions(msg);
                break;
              case "session": {
                const { type: _t, ...detail } = msg;
                setOpenSession(detail);
                break;
              }
              case "profile":
                setProfile({ resume: msg.resume, job: msg.job });
                break;
              case "caption":
                if (msg.source === "meeting") setInterim({ text: msg.text, at: Date.now() / 1000 });
                break;
              case "screen_started":
                setAnalyzing(true);
                break;
              case "screen_done":
              case "screen_cancelled":
                setAnalyzing(false);
                break;
              case "topics":
                setPractice((p) => ({ ...p, topics: msg.topics }));
                break;
              case "question":
                setPractice((p) => ({
                  ...p,
                  question: msg,
                  questionAt: Date.now() / 1000,
                  score: null,
                  scoreError: null,
                  scoringId: null,
                }));
                break;
              case "scoring":
                break; // acknowledged; the id was set when the request was sent
              case "score":
                setPractice((p) =>
                  p.scoringId === msg.request_id ? { ...p, score: msg, scoringId: null, scoreError: null } : p,
                );
                break;
              case "score_error":
                setPractice((p) =>
                  p.scoringId === msg.request_id ? { ...p, scoreError: msg.message, scoringId: null } : p,
                );
                break;
              case "history":
                setPractice((p) => ({ ...p, history: msg }));
                break;
            }
          },
        });
        clientRef.current = client;
        client.connect();
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setStatus("unavailable");
        setNotice({ kind: "error", text: err instanceof Error ? err.message : String(err) });
      });
    return () => {
      cancelled = true;
      clientRef.current?.close();
      clientRef.current = null;
    };
  }, []);

  // Keep the menu-bar capture dot in sync with the backend's view of capture.
  const capturing = session?.capturing ?? false;
  useEffect(() => {
    setCaptureIndicator(capturing).catch(() => {});
  }, [capturing]);

  const send = useCallback((msg: Parameters<BackendClient["send"]>[0]) => {
    if (!clientRef.current?.send(msg)) {
      setNotice({ kind: "error", text: "Not connected to the backend yet." });
      return false;
    }
    return true;
  }, []);

  const control = useCallback(
    (action: ControlAction) => {
      if (action === "start" || action === "resume") setNotice(null);
      send({ type: "control", action });
    },
    [send],
  );
  const setMode = useCallback((mode: AnswerMode) => void send({ type: "set_mode", mode }), [send]);
  const saveKey = useCallback(
    (provider: Provider, key: string) => void send({ type: "set_key", provider, key }),
    [send],
  );
  const deleteKey = useCallback((provider: Provider) => void send({ type: "delete_key", provider }), [send]);
  const setSources = useCallback(
    (sources: SourcesConfig) => {
      sourcesRef.current = sources;
      // Before the connection opens there is nothing to warn about: the choice is sent on connect.
      clientRef.current?.send({ type: "set_sources", sources });
    },
    [],
  );

  const nextQuestion = useCallback(
    (topic: string | null, level: Level | null) => void send({ type: "next_question", topic, level }),
    [send],
  );
  const scoreAnswer = useCallback(
    (answer: string) => {
      const q = practiceRef.current.question;
      if (!q) return;
      const requestId = `r${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
      if (send({ type: "score_answer", request_id: requestId, question_id: q.id, answer })) {
        setPractice((p) => ({ ...p, scoringId: requestId, score: null, scoreError: null }));
      }
    },
    [send],
  );
  const sendChat = useCallback((text: string) => void send({ type: "chat_send", text }), [send]);
  const practiceNext = useCallback(
    (topic: string | null, level: Level | null) => void send({ type: "practice_next", topic, level }),
    [send],
  );
  const practiceScore = useCallback(
    (id: number, answer: string) => void send({ type: "practice_score", id, answer }),
    [send],
  );
  const loadSessions = useCallback(() => void send({ type: "session_list" }), [send]);
  const showSession = useCallback(
    (id: number | null) => {
      if (id === null) setOpenSession(null);
      else send({ type: "session_get", id });
    },
    [send],
  );
  const deleteSession = useCallback(
    (id?: number) => {
      send(id === undefined ? { type: "session_delete" } : { type: "session_delete", id });
      setOpenSession((s) => (s && (id === undefined || s.id === id) ? null : s));
    },
    [send],
  );
  const askHeard = useCallback((text: string) => void send({ type: "ask_heard", text }), [send]);
  const setLiveStt = useCallback(
    (enabled: boolean) => void send({ type: "set_live_stt", enabled }),
    [send],
  );
  const loadProfile = useCallback(() => void send({ type: "get_profile" }), [send]);
  const saveProfile = useCallback(
    (resume: string, job: string) => void send({ type: "set_profile", resume, job }),
    [send],
  );
  const stopAnswer = useCallback((id: number) => void send({ type: "chat_stop", id }), [send]);
  const clearChat = useCallback(() => void send({ type: "chat_clear" }), [send]);
  const solveScreen = useCallback(() => void send({ type: "solve_screen" }), [send]);
  const analyzeScreen = useCallback(() => {
    if (send({ type: "analyze_screen" })) setAnalyzing(true);
  }, [send]);
  const loadHistory = useCallback(() => void send({ type: "get_history", limit: 50 }), [send]);
  const deleteHistory = useCallback(
    (id?: number) => void send(id === undefined ? { type: "delete_history" } : { type: "delete_history", id }),
    [send],
  );

  return {
    status,
    session,
    receivedAt,
    config,
    lines,
    levels,
    notice,
    dismissNotice: () => setNotice(null),
    clearTranscript: () => setLines([]),
    control,
    setMode,
    saveKey,
    deleteKey,
    setSources,
    practice,
    live,
    nextQuestion,
    scoreAnswer,
    loadHistory,
    deleteHistory,
    solveScreen,
    analyzeScreen,
    analyzing,
    chat,
    sendChat,
    practiceNext,
    practiceScore,
    sessions,
    openSession,
    loadSessions,
    showSession,
    deleteSession,
    profile,
    loadProfile,
    saveProfile,
    interim,
    askHeard,
    setLiveStt,
    stopAnswer,
    clearChat,
  };
}
