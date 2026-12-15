import type { AnswerMode } from "../lib/protocol";

const MODES: { id: AnswerMode; label: string }[] = [
  { id: "short", label: "Short" },
  { id: "detailed", label: "Detailed" },
  { id: "coding", label: "Coding" },
];

interface Props {
  mode: AnswerMode;
  disabled: boolean;
  onChange: (mode: AnswerMode) => void;
}

export function ModeTabs({ mode, disabled, onChange }: Props) {
  return (
    <div role="tablist" aria-label="Answer mode" className="flex rounded-lg bg-neutral-200 p-0.5 dark:bg-neutral-800">
      {MODES.map((m) => (
        <button
          key={m.id}
          role="tab"
          type="button"
          aria-selected={mode === m.id}
          disabled={disabled}
          onClick={() => onChange(m.id)}
          className={`flex-1 rounded-md px-2 py-1 text-xs font-medium disabled:opacity-50 ${
            mode === m.id
              ? "bg-white text-neutral-900 shadow-sm dark:bg-neutral-600 dark:text-white"
              : "text-neutral-600 dark:text-neutral-300"
          }`}
        >
          {m.label}
        </button>
      ))}
    </div>
  );
}
