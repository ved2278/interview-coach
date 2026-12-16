import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { Markdown } from "../lib/markdown";
import { clockTime, type ChatMessage, type SourceLabel } from "../lib/protocol";
import { LevelMeter } from "./Panes";
import { Solution } from "./PracticePane";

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
}

const LABEL = "mb-0.5 text-[10px] text-neutral-500";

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
        {m.solution ? (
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
    case "user":
      return (
        <div className="ml-10 flex flex-col items-end">
          <div className={LABEL}>You · {clockTime(m.at)}</div>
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
}: Props) {
  const [draft, setDraft] = useState("");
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

  const send = () => {
    const text = draft.trim();
    if (!text || !connected) return;
    onSend(text);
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
          {messages.length > 0 && (
            <button type="button" onClick={onClear} className="text-[10px] font-medium text-blue-600">
              Clear
            </button>
          )}
        </span>
      </h2>

      <div
        ref={boxRef}
        role="log"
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
        <p aria-live="off" aria-label="Live caption" className="mb-1.5 truncate text-[11px] text-neutral-500">
          {capturing ? (caption ? `Hearing: “${caption}”` : "Listening…") : " "}
        </p>
        <div className="flex items-end gap-1.5">
          <textarea
            ref={inputRef}
            rows={1}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKey}
            placeholder="Ask or follow up…"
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
            Send
          </button>
        </div>
      </div>
    </section>
  );
}
