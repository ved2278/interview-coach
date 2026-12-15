import { useEffect, useRef, type ReactNode } from "react";
import { clockTime, levelFraction, type SourceLabel, type TranscriptMessage } from "../lib/protocol";

function Pane({ title, extra, children }: { title: string; extra?: ReactNode; children: ReactNode }) {
  return (
    <section className="ic-pane flex min-h-[2.25rem] flex-1 flex-col overflow-hidden rounded-lg border border-neutral-200 dark:border-neutral-700">
      <h2 className="flex items-center gap-2 border-b border-neutral-200 px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-neutral-500 dark:border-neutral-700">
        <span>{title}</span>
        {extra && <span className="ml-auto flex items-center gap-2 normal-case">{extra}</span>}
      </h2>
      <div className="min-h-0 flex-1 overflow-y-auto px-3 py-2">{children}</div>
    </section>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="text-sm text-neutral-400">{children}</p>;
}

const LABEL: Record<SourceLabel, string> = { you: "You", meeting: "Meeting" };

export function LevelMeter({ source, db, active }: { source: SourceLabel; db: number; active: boolean }) {
  const pct = active ? Math.round(levelFraction(db) * 100) : 0;
  return (
    <span className="flex items-center gap-1 text-[10px] font-normal text-neutral-500" title={`${LABEL[source]} level`}>
      {LABEL[source]}
      <span
        role="meter"
        aria-label={`${LABEL[source]} audio level`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
        className="inline-block h-1.5 w-10 overflow-hidden rounded bg-neutral-300 dark:bg-neutral-700"
      >
        <span
          className={`block h-full ${source === "you" ? "bg-emerald-500" : "bg-sky-500"}`}
          style={{ width: `${pct}%` }}
        />
      </span>
    </span>
  );
}

interface TranscriptProps {
  lines: TranscriptMessage[];
  capturing: boolean;
  levels: Record<SourceLabel, number>;
  onClear: () => void;
}

export function TranscriptPane({ lines, capturing, levels, onClear }: TranscriptProps) {
  const endRef = useRef<HTMLDivElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const stickRef = useRef(true);

  // Follow new lines unless the user has scrolled up to read.
  useEffect(() => {
    if (stickRef.current) endRef.current?.scrollIntoView?.({ block: "end" });
  }, [lines.length]);

  const extra = (
    <>
      <LevelMeter source="you" db={levels.you} active={capturing} />
      <LevelMeter source="meeting" db={levels.meeting} active={capturing} />
      {lines.length > 0 && (
        <button type="button" onClick={onClear} className="text-[10px] font-medium text-blue-600">
          Clear
        </button>
      )}
    </>
  );

  return (
    <Pane title="Transcript" extra={extra}>
      <div
        ref={boxRef}
        onScroll={(e) => {
          const el = e.currentTarget;
          stickRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
        }}
      >
        {lines.length === 0 ? (
          <Empty>
            {capturing
              ? "Listening… speech appears here a moment after each sentence."
              : "Press Start to transcribe your microphone and the meeting audio."}
          </Empty>
        ) : (
          <ol className="space-y-1.5" aria-live="polite">
            {lines.map((l) => (
              <li key={`${l.source}-${l.at}`} className="text-sm leading-snug">
                <span
                  className={`mr-1.5 rounded px-1 py-px text-[10px] font-semibold ${
                    l.source === "you"
                      ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/50 dark:text-emerald-200"
                      : "bg-sky-100 text-sky-800 dark:bg-sky-900/50 dark:text-sky-200"
                  }`}
                >
                  {LABEL[l.source]}
                </span>
                <span className="mr-1.5 font-mono text-[10px] text-neutral-400">{clockTime(l.at)}</span>
                {l.text}
              </li>
            ))}
          </ol>
        )}
        <div ref={endRef} />
      </div>
    </Pane>
  );
}

export function AnswerPane() {
  return (
    <Pane title="Questions & answers">
      <Empty>
        Detected questions and answers are added in milestones 3–5. Pick the answer style
        above; it is already saved in the session.
      </Empty>
    </Pane>
  );
}
