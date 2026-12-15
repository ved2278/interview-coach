import type { ReactNode } from "react";

function Pane({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="ic-pane flex min-h-0 flex-1 flex-col rounded-lg border border-neutral-200 dark:border-neutral-700">
      <h2 className="border-b border-neutral-200 px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-neutral-500 dark:border-neutral-700">
        {title}
      </h2>
      <div className="min-h-0 flex-1 overflow-y-auto px-3 py-2">{children}</div>
    </section>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return <p className="text-sm text-neutral-400">{children}</p>;
}

export function TranscriptPane() {
  return (
    <Pane title="Transcript">
      <Empty>Live transcription is added in milestone 2 (audio + speech-to-text).</Empty>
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
