import { useEffect, useState } from "react";
import type { PracticeView } from "../hooks/useBackend";
import {
  type CodeSolution,
  clockTime,
  splitCode,
  type AnswerMode,
  type Level,
  type LiveCard,
  type ScoreMessage,
} from "../lib/protocol";

interface Props {
  practice: PracticeView;
  /** Interviewer questions detected live, newest first. */
  live?: LiveCard[];
  connected: boolean;
  mode: AnswerMode;
  /** Live "You" transcript since the question appeared. */
  spokenAnswer: string;
  onNext: (topic: string | null, level: Level | null) => void;
  onScore: (answer: string) => void;
  onLoadHistory: () => void;
  onDeleteHistory: (id?: number) => void;
  /** "Analyze Screen": solve the coding problem in the window you were working in. */
  onAnalyzeScreen?: () => void;
  analyzing?: boolean;
}

export function scoreColour(score: number): string {
  if (score >= 8) return "bg-emerald-600";
  if (score >= 5) return "bg-amber-500";
  return "bg-red-600";
}

function ScoreCard({ score }: { score: ScoreMessage }) {
  return (
    <div className="space-y-2 text-sm" aria-label="Score result">
      <div className="flex items-center gap-2">
        <span className={`rounded-md px-2 py-0.5 text-base font-bold text-white ${scoreColour(score.score)}`}>
          {score.score}/10
        </span>
        <span className="text-[11px] text-neutral-500">
          scored by {score.engine} · {score.mode}
        </span>
      </div>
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
          {score.missed.map((m) => (
            <li key={m} className="text-red-700 dark:text-red-300">
              ✗ {m}
            </li>
          ))}
        </ul>
      )}
      <div>
        <h4 className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-neutral-500">Model answer</h4>
        <Example text={score.model_answer} />
      </div>
    </div>
  );
}

function Example({ text }: { text: string }) {
  return (
    <div className="space-y-2">
      {splitCode(text).map((part, i) =>
        part.code ? (
          <pre
            key={i}
            className="overflow-x-auto rounded bg-neutral-900 p-2 font-mono text-xs text-neutral-100 dark:bg-black"
          >
            {part.text}
          </pre>
        ) : (
          <p key={i} className="whitespace-pre-wrap">
            {part.text}
          </p>
        ),
      )}
    </div>
  );
}

const H4 = "mb-1 text-[11px] font-semibold uppercase tracking-wide text-neutral-500";
const PRE = "overflow-x-auto rounded bg-neutral-900 p-2 font-mono text-xs text-neutral-100 dark:bg-black";

export function Solution({ sol, answer }: { sol: CodeSolution; answer?: string }) {
  const complexity = [
    sol.time_complexity && `Time ${sol.time_complexity}`,
    sol.space_complexity && `Space ${sol.space_complexity}`,
  ].filter(Boolean);
  return (
    <>
      {(sol.language || complexity.length > 0) && (
        <p className="text-xs text-neutral-600 dark:text-neutral-300" aria-label="Language and complexity">
          {[sol.language, ...complexity].filter(Boolean).join(" · ")}
        </p>
      )}
      {sol.problem && (
        <div>
          <h4 className={H4}>Problem</h4>
          <p className="whitespace-pre-wrap">{sol.problem}</p>
        </div>
      )}
      {sol.steps.length > 0 && (
        <div>
          <h4 className={H4}>Approach</h4>
          <ol aria-label="Approach" className="list-decimal space-y-0.5 pl-5">
            {sol.steps.map((step, i) => (
              <li key={i}>{step}</li>
            ))}
          </ol>
        </div>
      )}
      {sol.code && (
        <div>
          <h4 className={H4}>Solution{sol.language ? ` (${sol.language})` : ""}</h4>
          <pre aria-label="Solution code" className={PRE}>
            {sol.code}
          </pre>
        </div>
      )}
      {sol.examples.length > 0 && (
        <div>
          <h4 className={H4}>Example</h4>
          <ul aria-label="Examples" className="space-y-1">
            {sol.examples.map((ex, i) => (
              <li key={i} className="font-mono text-xs">
                <span className="text-neutral-500">Input:</span> {ex.input}
                <br />
                <span className="text-neutral-500">Output:</span> {ex.output}
                {ex.explanation && <span className="block font-sans text-neutral-500">{ex.explanation}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {sol.edge_cases.length > 0 && (
        <div>
          <h4 className={H4}>Edge cases</h4>
          <ul aria-label="Edge cases" className="space-y-0.5">
            {sol.edge_cases.map((e) => (
              <li key={e} className="text-emerald-700 dark:text-emerald-300">
                ✓ {e}
              </li>
            ))}
          </ul>
        </div>
      )}
      {answer && (
        <div>
          <h4 className={H4}>How to explain it</h4>
          <p className="whitespace-pre-wrap">{answer}</p>
        </div>
      )}
      {sol.extracted_code && (
        <details className="text-sm">
          <summary className="cursor-pointer text-xs text-neutral-500">Code found on screen</summary>
          <pre className={`mt-1 ${PRE}`}>{sol.extracted_code}</pre>
        </details>
      )}
    </>
  );
}

function LiveAnswer({ card }: { card: LiveCard }) {
  return (
    <div className="space-y-2 text-sm" aria-label="Live answer">
      <div className="rounded-md bg-blue-50 p-2 dark:bg-blue-900/30">
        <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-blue-700 dark:text-blue-300">
          {card.source === "screen" ? "From screen" : "Interviewer asked"} · {clockTime(card.at)}
        </div>
        <p className="font-medium">{card.question}</p>
      </div>
      {card.status === "answering" && <p className="text-xs text-neutral-500">Generating answer…</p>}
      {card.status === "error" && (
        <p role="alert" className="rounded bg-red-100 px-2 py-1 text-xs text-red-900 dark:bg-red-900/40 dark:text-red-200">
          {card.error}
        </p>
      )}
      {card.status === "ready" && card.solution && (
        <>
          <Solution sol={card.solution} answer={card.answer} />
          <p className="text-[11px] text-neutral-500">answered by {card.engine}</p>
        </>
      )}
      {card.status === "ready" && !card.solution && (
        <>
          <div>
            <h4 className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-neutral-500">Answer</h4>
            <p className="whitespace-pre-wrap">{card.answer}</p>
          </div>
          {card.key_points && card.key_points.length > 0 && (
            <div>
              <h4 className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-neutral-500">Key points</h4>
              <ul aria-label="Key points" className="space-y-0.5">
                {card.key_points.map((k) => (
                  <li key={k} className="text-emerald-700 dark:text-emerald-300">
                    ✓ {k}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {card.example && (
            <div>
              <h4 className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-neutral-500">Example</h4>
              <Example text={card.example} />
            </div>
          )}
          <p className="text-[11px] text-neutral-500">answered by {card.engine}</p>
        </>
      )}
    </div>
  );
}

function History({
  practice,
  onDelete,
}: {
  practice: PracticeView;
  onDelete: (id?: number) => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const h = practice.history;
  const name = (topic: string) => practice.topics.find((t) => t.id === topic)?.name ?? topic;
  if (!h) return <p className="text-sm text-neutral-400">Loading history…</p>;
  if (h.attempts.length === 0) return <p className="text-sm text-neutral-400">No practice attempts yet.</p>;
  return (
    <div className="space-y-3 text-sm">
      <table className="w-full text-xs" aria-label="Average score by topic">
        <thead>
          <tr className="text-left text-neutral-500">
            <th className="font-medium">Topic</th>
            <th className="font-medium">Attempts</th>
            <th className="font-medium">Average</th>
          </tr>
        </thead>
        <tbody>
          {h.stats.map((s) => (
            <tr key={s.topic}>
              <td>{name(s.topic)}</td>
              <td>{s.count}</td>
              <td>{s.average.toFixed(1)}/10</td>
            </tr>
          ))}
        </tbody>
      </table>
      <ol className="space-y-1" aria-label="Recent attempts">
        {h.attempts.map((a) => (
          <li key={a.id} className="flex items-start gap-2">
            <span className={`mt-0.5 rounded px-1 text-[10px] font-bold text-white ${scoreColour(a.score)}`}>
              {a.score}
            </span>
            <span className="flex-1">{a.question}</span>
            <span className="font-mono text-[10px] text-neutral-400">{clockTime(a.at)}</span>
            <button
              type="button"
              aria-label={`Delete attempt ${a.id}`}
              onClick={() => onDelete(a.id)}
              className="text-neutral-400 hover:text-red-600"
            >
              ×
            </button>
          </li>
        ))}
      </ol>
      {confirming ? (
        <div className="flex items-center gap-2 text-xs">
          <span>Delete all practice history permanently?</span>
          <button
            type="button"
            onClick={() => {
              onDelete();
              setConfirming(false);
            }}
            className="rounded bg-red-600 px-2 py-0.5 text-white"
          >
            Delete all
          </button>
          <button type="button" onClick={() => setConfirming(false)} className="text-neutral-500">
            Cancel
          </button>
        </div>
      ) : (
        <button type="button" onClick={() => setConfirming(true)} className="text-xs text-red-600">
          Delete all history…
        </button>
      )}
    </div>
  );
}

export function PracticePane({
  practice,
  live = [],
  connected,
  mode,
  spokenAnswer,
  onNext,
  onScore,
  onLoadHistory,
  onDeleteHistory,
  onAnalyzeScreen,
  analyzing = false,
}: Props) {
  const [topic, setTopic] = useState<string>("");
  const [level, setLevel] = useState<string>("");
  const [answer, setAnswer] = useState("");
  const [edited, setEdited] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const q = practice.question;

  // New question: start a fresh answer.
  useEffect(() => {
    setAnswer("");
    setEdited(false);
  }, [q?.id, practice.questionAt]);

  // Follow the live transcript until the user edits the answer by hand.
  useEffect(() => {
    if (!edited) setAnswer(spokenAnswer);
  }, [spokenAnswer, edited]);

  const scoring = practice.scoringId !== null;
  // A question detected live takes over the pane until the user asks for a new practice question.
  const latestLive = live[0];
  const showLive = !!latestLive && (!q || latestLive.at > practice.questionAt);

  // A newly detected question replaces the history view too.
  useEffect(() => {
    if (latestLive) setShowHistory(false);
  }, [latestLive?.id]);
  const select = "rounded border border-neutral-300 bg-transparent px-1 py-0.5 text-xs dark:border-neutral-600";

  return (
    <section className="ic-pane flex min-h-[2.25rem] flex-[1.6] flex-col overflow-hidden rounded-lg border border-neutral-200 dark:border-neutral-700">
      <h2 className="flex flex-wrap items-center gap-1.5 border-b border-neutral-200 px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-neutral-500 dark:border-neutral-700">
        <span className="mr-auto">Practice coach</span>
        <select aria-label="Topic" value={topic} onChange={(e) => setTopic(e.target.value)} className={`${select} normal-case`}>
          <option value="">All topics</option>
          {practice.topics.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name}
            </option>
          ))}
        </select>
        <select aria-label="Level" value={level} onChange={(e) => setLevel(e.target.value)} className={`${select} normal-case`}>
          <option value="">Any level</option>
          <option value="mid">Mid</option>
          <option value="senior">Senior</option>
        </select>
        <button
          type="button"
          disabled={!connected}
          onClick={() => {
            setShowHistory(false);
            onNext(topic || null, (level || null) as Level | null);
          }}
          className="rounded bg-blue-600 px-2 py-0.5 text-xs font-medium normal-case text-white disabled:opacity-40"
        >
          {q ? "Next question" : "New question"}
        </button>
        <button
          type="button"
          disabled={!connected}
          onClick={() => {
            const next = !showHistory;
            setShowHistory(next);
            if (next) onLoadHistory();
          }}
          className="rounded bg-neutral-200 px-2 py-0.5 text-xs font-medium normal-case text-neutral-900 disabled:opacity-40 dark:bg-neutral-700 dark:text-neutral-100"
        >
          {showHistory ? "Back" : "History"}
        </button>
        {onAnalyzeScreen && (
          <button
            type="button"
            disabled={!connected || analyzing}
            aria-busy={analyzing}
            title="Solve the coding question in the window you were just using"
            onClick={() => {
              setShowHistory(false);
              onAnalyzeScreen();
            }}
            className="rounded bg-neutral-200 px-2 py-0.5 text-xs font-medium normal-case text-neutral-900 disabled:opacity-40 dark:bg-neutral-700 dark:text-neutral-100"
          >
            Analyze Screen
          </button>
        )}
      </h2>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-3 py-2">
        {showHistory ? (
          <History practice={practice} onDelete={onDeleteHistory} />
        ) : showLive ? (
          <>
            <LiveAnswer card={latestLive} />
            {live.length > 1 && (
              <div className="space-y-1 border-t border-neutral-200 pt-2 dark:border-neutral-700">
                <h4 className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500">Earlier questions</h4>
                {live.slice(1).map((c) => (
                  <details key={c.id} className="text-sm">
                    <summary className="cursor-pointer">{c.question}</summary>
                    <div className="mt-1">
                      <LiveAnswer card={c} />
                    </div>
                  </details>
                ))}
              </div>
            )}
          </>
        ) : !q ? (
          <p className="text-sm text-neutral-400">
            Pick a topic and press New question. Press Start to answer out loud (your words appear in the
            answer box), or type your answer, then press Score answer.
          </p>
        ) : (
          <>
            <div className="rounded-md bg-blue-50 p-2 text-sm dark:bg-blue-900/30">
              <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-blue-700 dark:text-blue-300">
                {q.topic_name} · {q.level}
              </div>
              <p className="font-medium">{q.text}</p>
            </div>
            <label className="block text-[11px] font-semibold uppercase tracking-wide text-neutral-500">
              Your answer
              <textarea
                aria-label="Your answer"
                value={answer}
                onChange={(e) => {
                  setAnswer(e.target.value);
                  setEdited(true);
                }}
                rows={4}
                placeholder="Speak after pressing Start, or type here…"
                className="mt-1 block w-full rounded border border-neutral-300 bg-transparent p-1.5 text-sm font-normal normal-case tracking-normal text-neutral-900 dark:border-neutral-600 dark:text-neutral-100"
              />
            </label>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={!connected || scoring || answer.trim().length < 3}
                onClick={() => onScore(answer)}
                className="rounded bg-emerald-600 px-2.5 py-1 text-xs font-medium text-white disabled:opacity-40"
              >
                {scoring ? "Scoring…" : "Score answer"}
              </button>
              <span className="text-[11px] text-neutral-500">Answer style: {mode}</span>
              {edited && (
                <button
                  type="button"
                  onClick={() => setEdited(false)}
                  className="ml-auto text-[11px] text-blue-600"
                >
                  Use transcript
                </button>
              )}
            </div>
            {practice.scoreError && (
              <p role="alert" className="rounded bg-red-100 px-2 py-1 text-xs text-red-900 dark:bg-red-900/40 dark:text-red-200">
                {practice.scoreError}
              </p>
            )}
            {practice.score && <ScoreCard score={practice.score} />}
          </>
        )}
      </div>
    </section>
  );
}
