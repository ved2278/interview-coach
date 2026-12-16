import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { Markdown } from "../lib/markdown";
import {
  clockTime,
  pendingPractice,
  type ChatMessage,
  type ChatScore,
  type Level,
  type ServerMessage,
  type SessionDetail,
  type SourceLabel,
  type Topic,
} from "../lib/protocol";
import { LevelMeter } from "./Panes";
import { scoreColour, Solution } from "./PracticePane";

type Sessions = Extract<ServerMessage, { type: "sessions" }>;

interface Props {
  messages: ChatMessage[];
  connected: boolean;
  capturing: boolean;
  levels: Record<SourceLabel, number>;
  /** What the meeting audio said a moment ago (empty when nothing recent). */
  caption: string;
  analyzing: boolean;
  onSend: (text: string) => void;
  onStop: (answerId: number) => void;
  onClear: () => void;
  onAnalyzeScreen: () => void;
  /** Answer what the caption shows (a question the detection missed). */
  onAnswerCaption?: (text: string) => void;
  /** Practice coach inside the chat. */
  topics?: Topic[];
  onPracticeNext?: (topic: string | null, level: Level | null) => void;
  onPracticeScore?: (practiceId: number, answer: string) => void;
  /** Your spoken words since a moment (unix seconds), for scoring a practice answer. */
  spokenSince?: (at: number) => string;
  /** Past interviews. */
  sessions?: Sessions | null;
  openSession?: SessionDetail | null;
  onLoadSessions?: () => void;
  onShowSession?: (id: number | null) => void;
  onDeleteSession?: (id?: number) => void;
}

const H4 = "mb-1 text-[11px] font-semibold uppercase tracking-wide text-neutral-500";

function ScoreView({ score }: { score: ChatScore }) {
  return (
    <div className="space-y-2" aria-label="Score result">
      <span className={`inline-block rounded-md px-2 py-0.5 text-base font-bold text-white ${scoreColour(score.score)}`}>
        {score.score}/10
      </span>
      {score.feedback && <p>{score.feedback}</p>}
      {score.covered.length > 0 && (
        <ul aria-label="Covered" className="space-y-0.5">
          {score.covered.map((c) => (
            <li key={c} className="text-emerald-700 dark:text-emerald-300">
              ✓ {c}
            </li>
          ))}
        </ul>
      )}
      {score.missed.length > 0 && (
        <ul aria-label="Missed" className="space-y-0.5">
          {score.missed.map((c) => (
            <li key={c} className="text-red-700 dark:text-red-300">
              ✗ {c}
            </li>
          ))}
        </ul>
      )}
      {score.model_answer && (
        <div>
          <h4 className={H4}>Model answer</h4>
          <Markdown text={score.model_answer} />
        </div>
      )}
    </div>
  );
}

function when(unix: number): string {
  const d = new Date(unix * 1000);
  return `${d.toLocaleDateString(undefined, { day: "numeric", month: "short" })} ${clockTime(unix)}`;
}

const LABEL = "mb-0.5 text-[10px] text-neutral-500";
const SELECT = "rounded border border-neutral-300 bg-transparent px-1 py-0.5 text-xs dark:border-neutral-600";

function seconds(ms?: number) {
  return ms ? ` · ${(ms / 1000).toFixed(1)} s` : "";
}

function Answer({ m, onStop }: { m: ChatMessage; onStop: (id: number) => void }) {
  const streaming = m.status === "streaming";
  const [copied, setCopied] = useState(false);
  const copy = () => {
    const text = m.solution?.code || m.text;
    navigator.clipboard?.writeText(text).then(
      () => {
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1500);
      },
      () => {},
    );
  };
  return (
    <div className="ml-6" aria-label="Answer" aria-busy={streaming}>
      <div className="rounded-lg border border-blue-200 bg-blue-50/90 px-2.5 py-2 text-sm leading-relaxed dark:border-blue-800 dark:bg-blue-950/60">
        {m.score ? (
          <ScoreView score={m.score} />
        ) : m.solution ? (
          <div className="space-y-2">
            <Solution sol={m.solution} answer={m.text} />
          </div>
        ) : streaming && !m.text ? (
          <p className="text-xs text-neutral-500">Thinking…</p>
        ) : (
          <Markdown text={m.text} cursor={streaming} />
        )}
        {m.status === "error" && (
          <p role="alert" className="mt-2 rounded bg-red-100 px-2 py-1 text-xs text-red-900 dark:bg-red-900/40 dark:text-red-200">
            {m.error}
          </p>
        )}
      </div>
      <div className="mt-0.5 flex items-center gap-2 text-[10px] text-neutral-500">
        {streaming ? (
          <button type="button" onClick={() => onStop(m.id)} className="font-medium text-blue-600">
            Stop
          </button>
        ) : (
          <>
            {m.status === "stopped" && <span>Stopped</span>}
            {m.engine && (
              <span>
                {m.engine}
                {seconds(m.ms)}
              </span>
            )}
            {m.text && (
              <button type="button" onClick={copy} className="ml-auto font-medium text-blue-600">
                {copied ? "Copied" : "Copy"}
              </button>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function Message({ m, onStop }: { m: ChatMessage; onStop: (id: number) => void }) {
  switch (m.role) {
    case "assistant":
      return <Answer m={m} onStop={onStop} />;
    case "practice":
      return (
        <div className="mr-10">
          <div className={LABEL}>
            Practice{m.practice?.topic_name ? ` · ${m.practice.topic_name}` : ""}
            {m.practice?.level ? ` · ${m.practice.level}` : ""} · {clockTime(m.at)}
          </div>
          <div className="rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1.5 text-sm font-medium dark:border-amber-700 dark:bg-amber-950/40">
            {m.text}
          </div>
        </div>
      );
    case "user":
      return (
        <div className="ml-10 flex flex-col items-end">
          <div className={LABEL}>
            {m.practice?.answer_to ? "Your answer" : "You"} · {clockTime(m.at)}
          </div>
          <div className="whitespace-pre-wrap rounded-lg border border-neutral-300 px-2.5 py-1.5 text-sm dark:border-neutral-600">
            {m.text}
          </div>
        </div>
      );
    case "screen":
      return (
        <div className="mr-10">
          <div className={LABEL}>From screen · {clockTime(m.at)}</div>
          <div className="rounded-lg bg-neutral-100 px-2.5 py-1.5 text-sm font-medium dark:bg-neutral-800">
            {m.title || m.text}
          </div>
        </div>
      );
    default:
      return (
        <div className="mr-10">
          <div className={LABEL}>Interviewer · {clockTime(m.at)}</div>
          <div className="rounded-lg bg-neutral-100 px-2.5 py-1.5 text-sm font-medium dark:bg-neutral-800">
            {m.text}
          </div>
        </div>
      );
  }
}

export function ChatView({
  messages,
  connected,
  capturing,
  levels,
  caption,
  analyzing,
  onSend,
  onStop,
  onClear,
  onAnalyzeScreen,
  onAnswerCaption,
  topics = [],
  onPracticeNext,
  onPracticeScore,
  spokenSince = () => "",
  sessions = null,
  openSession = null,
  onLoadSessions,
  onShowSession,
  onDeleteSession,
}: Props) {
  const [draft, setDraft] = useState("");
  const [panel, setPanel] = useState<"chat" | "history">("chat");
  const [practiceOpen, setPracticeOpen] = useState(false);
  const [topic, setTopic] = useState("");
  const [level, setLevel] = useState("");
  const [confirm, setConfirm] = useState<number | "all" | null>(null);
  const pending = pendingPractice(messages);
  const boxRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const stickRef = useRef(true);
  const [away, setAway] = useState(false);

  // Follow the newest words unless the user scrolled up to read.
  const last = messages[messages.length - 1];
  const growth = `${messages.length}:${last?.text.length ?? 0}:${last?.status ?? ""}`;
  useLayoutEffect(() => {
    const el = boxRef.current;
    if (el && stickRef.current) el.scrollTop = el.scrollHeight;
  }, [growth]);

  // Grow the input with its text, up to about four lines.
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 96)}px`;
  }, [draft]);

  const scoring = practiceOpen && !!pending && !!onPracticeScore;
  const send = () => {
    const text = draft.trim();
    if (!text || !connected) return;
    if (scoring && pending) onPracticeScore?.(pending.id, text);
    else onSend(text);
    setDraft("");
    stickRef.current = true;
    setAway(false);
  };

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send();
    }
  };

  const jump = () => {
    const el = boxRef.current;
    if (el) el.scrollTop = el.scrollHeight;
    stickRef.current = true;
    setAway(false);
  };

  return (
    <section className="ic-pane relative flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-neutral-200 dark:border-neutral-700">
      <h2 className="flex items-center gap-2 border-b border-neutral-200 px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-neutral-500 dark:border-neutral-700">
        <span>Interview</span>
        <span className="ml-auto flex items-center gap-2 normal-case">
          <LevelMeter source="you" db={levels.you} active={capturing} />
          <LevelMeter source="meeting" db={levels.meeting} active={capturing} />
          {onPracticeNext && (
            <button
              type="button"
              aria-pressed={practiceOpen}
              onClick={() => setPracticeOpen((v) => !v)}
              className={`text-[10px] font-medium ${practiceOpen ? "text-amber-600" : "text-blue-600"}`}
            >
              Practice
            </button>
          )}
          {onLoadSessions && (
            <button
              type="button"
              aria-pressed={panel === "history"}
              onClick={() => {
                const next = panel === "history" ? "chat" : "history";
                setPanel(next);
                setConfirm(null);
                if (next === "history") onLoadSessions();
                else onShowSession?.(null);
              }}
              className="text-[10px] font-medium text-blue-600"
            >
              {panel === "history" ? "Back" : "History"}
            </button>
          )}
          {messages.length > 0 && panel === "chat" && (
            <button type="button" onClick={onClear} title="Start a new interview; this one stays in History" className="text-[10px] font-medium text-blue-600">
              New
            </button>
          )}
        </span>
      </h2>

      {panel === "history" && (
        <div aria-label="Interview history" className="min-h-0 flex-1 space-y-2 overflow-y-auto px-3 py-2 text-sm">
          {openSession ? (
            <>
              <div className="flex items-center gap-2">
                <button type="button" onClick={() => onShowSession?.(null)} className="text-[11px] font-medium text-blue-600">
                  ← All interviews
                </button>
                <span className="ml-auto text-[10px] text-neutral-500">{when(openSession.started)}</span>
              </div>
              <p className="font-medium">{openSession.title}</p>
              <div className="space-y-3">
                {openSession.messages.map((m) => (
                  <Message key={m.id} m={m.status === "streaming" ? { ...m, status: "stopped" } : m} onStop={() => {}} />
                ))}
              </div>
              {openSession.transcript.length > 0 && (
                <details className="pt-1">
                  <summary className="cursor-pointer text-xs text-neutral-500">
                    Full transcript ({openSession.transcript.length} lines)
                  </summary>
                  <ol className="mt-1 space-y-1" aria-label="Full transcript">
                    {openSession.transcript.map((t, i) => (
                      <li key={i} className="text-xs leading-snug">
                        <span className="mr-1 font-semibold">{t.source === "you" ? "You" : "Meeting"}</span>
                        <span className="mr-1 font-mono text-[10px] text-neutral-400">{clockTime(t.at)}</span>
                        {t.text}
                      </li>
                    ))}
                  </ol>
                </details>
              )}
            </>
          ) : !sessions ? (
            <p className="text-neutral-400">Loading…</p>
          ) : (
            <>
              {sessions.sessions.length === 0 ? (
                <p className="text-neutral-400">No saved interviews yet. Every conversation is saved here automatically.</p>
              ) : (
                <ul className="divide-y divide-neutral-200 dark:divide-neutral-700">
                  {sessions.sessions.map((x) => (
                    <li key={x.id} className="flex items-center gap-2 py-1.5">
                      <button type="button" onClick={() => onShowSession?.(x.id)} className="min-w-0 flex-1 text-left">
                        <span className="block truncate">{x.title}</span>
                        <span className="text-[10px] text-neutral-500">
                          {when(x.started)} · {x.questions} {x.questions === 1 ? "message" : "messages"}
                          {x.id === sessions.current ? " · current" : ""}
                        </span>
                      </button>
                      {confirm === x.id ? (
                        <button type="button" onClick={() => { onDeleteSession?.(x.id); setConfirm(null); }} className="text-[10px] font-medium text-red-600">
                          Confirm delete
                        </button>
                      ) : (
                        <button type="button" onClick={() => setConfirm(x.id)} aria-label={`Delete ${x.title}`} className="text-[10px] text-neutral-500">
                          Delete
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              {sessions.practice.length > 0 && (
                <div className="pt-1">
                  <h4 className={H4}>Practice average by topic</h4>
                  <ul aria-label="Practice averages" className="space-y-0.5 text-xs">
                    {sessions.practice.map((st) => (
                      <li key={st.topic} className="flex justify-between">
                        <span>{topics.find((t) => t.id === st.topic)?.name ?? st.topic}</span>
                        <span className="tabular-nums text-neutral-500">
                          {st.average.toFixed(1)}/10 · {st.count}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {sessions.sessions.length > 0 &&
                (confirm === "all" ? (
                  <button type="button" onClick={() => { onDeleteSession?.(); setConfirm(null); }} className="text-[11px] font-medium text-red-600">
                    Confirm: delete every saved interview
                  </button>
                ) : (
                  <button type="button" onClick={() => setConfirm("all")} className="text-[11px] text-neutral-500">
                    Delete all
                  </button>
                ))}
            </>
          )}
        </div>
      )}

      <div
        ref={boxRef}
        role="log"
        hidden={panel === "history"}
        aria-label="Conversation"
        onScroll={(e) => {
          const el = e.currentTarget;
          const atEnd = el.scrollHeight - el.scrollTop - el.clientHeight < 48;
          stickRef.current = atEnd;
          setAway(!atEnd);
        }}
        className="min-h-0 flex-1 space-y-3 overflow-y-auto px-3 py-2"
      >
        {messages.length === 0 ? (
          <p className="text-sm text-neutral-400">
            {capturing
              ? "Listening… the interviewer's questions and their answers appear here."
              : "Press Start Interview to listen, or type a question below."}
          </p>
        ) : (
          messages.map((m) => <Message key={m.id} m={m} onStop={onStop} />)
        )}
      </div>

      {away && (
        <button
          type="button"
          onClick={jump}
          className="absolute bottom-24 left-1/2 -translate-x-1/2 rounded-full bg-neutral-800 px-3 py-1 text-[11px] font-medium text-white shadow dark:bg-neutral-200 dark:text-neutral-900"
        >
          Jump to latest
        </button>
      )}

      <div className="border-t border-neutral-200 px-3 py-2 dark:border-neutral-700">
        {practiceOpen && onPracticeNext && (
          <div aria-label="Practice" className="mb-2 space-y-1 rounded-md bg-amber-50 p-1.5 dark:bg-amber-950/40">
            <div className="flex flex-wrap items-center gap-1">
              <select aria-label="Topic" value={topic} onChange={(e) => setTopic(e.target.value)} className={SELECT}>
                <option value="">All topics</option>
                {topics.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
              <select aria-label="Level" value={level} onChange={(e) => setLevel(e.target.value)} className={SELECT}>
                <option value="">Any level</option>
                <option value="mid">Mid</option>
                <option value="senior">Senior</option>
              </select>
              <button
                type="button"
                disabled={!connected}
                onClick={() => {
                  onPracticeNext(topic || null, (level || null) as Level | null);
                  setPanel("chat");
                  stickRef.current = true;
                }}
                className="rounded bg-amber-600 px-2 py-0.5 text-xs font-medium text-white disabled:opacity-40"
              >
                {pending ? "Next question" : "New question"}
              </button>
              <button
                type="button"
                disabled={!connected || !pending}
                onClick={() => {
                  if (!pending) return;
                  const answer = draft.trim() || spokenSince(pending.at).trim();
                  onPracticeScore?.(pending.id, answer);
                  setDraft("");
                  stickRef.current = true;
                }}
                className="rounded bg-neutral-200 px-2 py-0.5 text-xs font-medium text-neutral-900 disabled:opacity-40 dark:bg-neutral-700 dark:text-neutral-100"
              >
                Score answer
              </button>
            </div>
            <p className="text-[10px] text-amber-800 dark:text-amber-200">
              {pending
                ? "Answer out loud (with Start Interview on) or type it below, then press Score answer."
                : "Pick a topic and press New question."}
            </p>
          </div>
        )}
        <div className="mb-1.5 flex items-center gap-2">
          <p aria-live="off" aria-label="Live caption" className="min-w-0 flex-1 truncate text-[11px] text-neutral-500">
            {capturing ? (caption ? `Hearing: “${caption}”` : "Listening…") : "\u00a0"}
          </p>
          {capturing && caption && onAnswerCaption && (
            <button
              type="button"
              disabled={!connected}
              title="Answer this now (for a question that wasn't picked up)"
              onClick={() => {
                onAnswerCaption(caption);
                stickRef.current = true;
              }}
              className="shrink-0 rounded bg-blue-100 px-1.5 py-0.5 text-[10px] font-medium text-blue-700 disabled:opacity-40 dark:bg-blue-900/50 dark:text-blue-200"
            >
              Answer
            </button>
          )}
        </div>
        <div className="flex items-end gap-1.5">
          <textarea
            ref={inputRef}
            rows={1}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKey}
            placeholder={scoring ? "Type your answer, then Enter to score…" : "Ask or follow up…"}
            aria-label="Ask or follow up"
            className="min-h-[2rem] flex-1 resize-none rounded-2xl border border-neutral-300 bg-transparent px-3 py-1.5 text-sm outline-none focus:border-blue-500 dark:border-neutral-600"
          />
          <button
            type="button"
            disabled={!connected || analyzing}
            aria-busy={analyzing}
            title="Solve the coding question in the window you were just using"
            onClick={onAnalyzeScreen}
            className="h-8 rounded-md bg-neutral-200 px-2 text-xs font-medium text-neutral-900 disabled:opacity-40 dark:bg-neutral-700 dark:text-neutral-100"
          >
            Analyze Screen
          </button>
          <button
            type="button"
            disabled={!connected || !draft.trim()}
            onClick={send}
            className="h-8 rounded-md bg-blue-600 px-3 text-xs font-medium text-white disabled:opacity-40"
          >
            {scoring ? "Score" : "Send"}
          </button>
        </div>
      </div>
    </section>
  );
}
