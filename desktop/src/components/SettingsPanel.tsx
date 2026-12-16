import { useEffect, useState } from "react";
import type { ConfigMessage, Provider, SourceLabel } from "../lib/protocol";
import { clampOpacity, MIN_OPACITY, type Theme, type UiSettings } from "../lib/settings";

interface Props {
  settings: UiSettings;
  onChange: (next: UiSettings) => void;
  onClose: () => void;
  config: ConfigMessage | null;
  onSaveKey: (provider: Provider, key: string) => void;
  onDeleteKey: (provider: Provider) => void;
  /** Your resume and the job description (stored only on this Mac). */
  profile?: { resume: string; job: string } | null;
  onLoadProfile?: () => void;
  onSaveProfile?: (resume: string, job: string) => void;
  onLiveStt?: (enabled: boolean) => void;
}

const LIMIT = 20000;

function AboutYou({
  profile,
  onLoad,
  onSave,
}: {
  profile: { resume: string; job: string } | null;
  onLoad: () => void;
  onSave: (resume: string, job: string) => void;
}) {
  const [resume, setResume] = useState("");
  const [job, setJob] = useState("");
  const [dirty, setDirty] = useState(false);
  const [saved, setSaved] = useState(false);
  useEffect(() => onLoad(), [onLoad]);
  useEffect(() => {
    if (profile && !dirty) {
      setResume(profile.resume);
      setJob(profile.job);
    }
  }, [profile, dirty]);
  const area =
    "w-full resize-y rounded border border-neutral-300 bg-transparent px-1.5 py-1 text-xs dark:border-neutral-600";
  return (
    <form
      aria-label="About you"
      className="space-y-1.5"
      onSubmit={(e) => {
        e.preventDefault();
        onSave(resume, job);
        setDirty(false);
        setSaved(true);
      }}
    >
      <label className="block space-y-0.5">
        <span className="text-xs font-medium">Resume or background</span>
        <textarea
          aria-label="Resume"
          rows={4}
          maxLength={LIMIT}
          value={resume}
          placeholder="Paste your resume, or a few lines about your roles, projects and tools"
          onChange={(e) => {
            setResume(e.target.value);
            setDirty(true);
            setSaved(false);
          }}
          className={area}
        />
      </label>
      <label className="block space-y-0.5">
        <span className="text-xs font-medium">Job description</span>
        <textarea
          aria-label="Job description"
          rows={3}
          maxLength={LIMIT}
          value={job}
          placeholder="Paste the job description for the role you're interviewing for"
          onChange={(e) => {
            setJob(e.target.value);
            setDirty(true);
            setSaved(false);
          }}
          className={area}
        />
      </label>
      <div className="flex items-center gap-1">
        <button type="submit" disabled={!dirty} className="rounded bg-blue-600 px-2 py-0.5 text-xs text-white disabled:opacity-40">
          Save
        </button>
        {(resume || job) && (
          <button
            type="button"
            onClick={() => {
              setResume("");
              setJob("");
              onSave("", "");
              setDirty(false);
              setSaved(true);
            }}
            className="rounded bg-neutral-200 px-2 py-0.5 text-xs text-neutral-900 dark:bg-neutral-700 dark:text-neutral-100"
          >
            Clear
          </button>
        )}
        {saved && <span className="text-xs text-emerald-600">Saved</span>}
      </div>
      <p className="text-[11px] text-neutral-500">
        Stored only on this Mac. Sent with each question to your AI provider so answers like “tell me about
        yourself” use your real background.
      </p>
    </form>
  );
}

const SPEECH: { id: Provider; label: string; hint: string }[] = [
  { id: "deepgram", label: "Deepgram", hint: "console.deepgram.com → API Keys ($200 free credit)" },
  { id: "groq", label: "Groq", hint: "console.groq.com → API Keys (free daily limit; also used for AI answers)" },
];
const AI: { id: Provider; label: string; hint: string }[] = [
  {
    id: "mistral",
    label: "Mistral",
    hint: "console.mistral.ai → Experiment plan (free) → API Keys. Turn off data training in Admin → Privacy.",
  },
  { id: "anthropic", label: "Claude (optional, paid)", hint: "platform.claude.com → API Keys. Pennies per answer." },
];

function KeyRow({
  label,
  hint,
  saved,
  status,
  onSave,
  onDelete,
}: {
  label: string;
  hint: string;
  saved: boolean;
  status: string | null;
  onSave: (key: string) => void;
  onDelete: () => void;
}) {
  const [value, setValue] = useState("");
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between gap-2">
        <span className="font-medium">{label}</span>
        <span className={`text-xs ${saved ? "text-emerald-600" : "text-neutral-500"}`}>
          {saved ? "✓ saved in Keychain" : "not set"}
        </span>
      </div>
      <form
        className="flex gap-1"
        onSubmit={(e) => {
          e.preventDefault();
          if (value.trim()) onSave(value.trim());
          setValue("");
        }}
      >
        <input
          type="password"
          aria-label={`${label} API key`}
          autoComplete="off"
          spellCheck={false}
          placeholder={saved ? "Replace key…" : "Paste API key"}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          className="min-w-0 flex-1 rounded border border-neutral-300 bg-transparent px-1.5 py-0.5 text-xs dark:border-neutral-600"
        />
        <button type="submit" disabled={!value.trim()} className="rounded bg-blue-600 px-2 text-xs text-white disabled:opacity-40">
          Save
        </button>
        {saved && (
          <button type="button" onClick={onDelete} className="rounded bg-neutral-200 px-2 text-xs text-neutral-900 dark:bg-neutral-700 dark:text-neutral-100">
            Remove
          </button>
        )}
      </form>
      <p className="text-[11px] text-neutral-500">{status ?? hint}</p>
    </div>
  );
}

export function SettingsPanel({
  settings,
  onChange,
  onClose,
  config,
  onSaveKey,
  onDeleteKey,
  profile = null,
  onLoadProfile,
  onSaveProfile,
  onLiveStt,
}: Props) {
  const devices = config?.devices ?? [];
  const engineNote = (name: string): string | null => {
    const e = config?.engines.find((x) => x.name === name && x.last_error) ?? config?.llm.find((x) => x.name === name);
    if (!e?.last_error) return null;
    return e.cooling_down_s > 0 ? `${e.last_error} (retrying in ${e.cooling_down_s}s)` : e.last_error;
  };
  const setSource = (label: SourceLabel, patch: Partial<UiSettings["sources"]["you"]>) =>
    onChange({ ...settings, sources: { ...settings.sources, [label]: { ...settings.sources[label], ...patch } } });

  const deviceSelect = (label: SourceLabel, name: string) => {
    const current = settings.sources[label].device;
    const options = current && !devices.includes(current) ? [...devices, current] : devices;
    return (
      <select
        aria-label={`${name} device`}
        value={current ?? ""}
        disabled={!settings.sources[label].enabled}
        onChange={(e) => setSource(label, { device: e.target.value || null })}
        className="max-w-[60%] rounded border border-neutral-300 bg-transparent px-1 py-0.5 text-xs disabled:opacity-50 dark:border-neutral-600"
      >
        {label === "you" && <option value="">System default</option>}
        {options.map((d) => (
          <option key={d} value={d}>
            {d}
            {!devices.includes(d) ? " (not found)" : ""}
          </option>
        ))}
      </select>
    );
  };

  return (
    <div
      role="dialog"
      aria-label="Settings"
      className="ic-pane max-h-[70vh] space-y-3 overflow-y-auto rounded-lg border border-neutral-200 p-3 text-sm dark:border-neutral-700"
    >
      <h3 className="text-[11px] font-semibold uppercase tracking-wide text-neutral-500">Speech-to-text keys</h3>
      {SPEECH.map((p) => (
        <KeyRow
          key={p.id}
          {...p}
          saved={config?.keys[p.id] ?? false}
          status={engineNote(p.id)}
          onSave={(k) => onSaveKey(p.id, k)}
          onDelete={() => onDeleteKey(p.id)}
        />
      ))}
      <p className="text-[11px] text-neutral-500">
        Speech: Deepgram first, then Groq, then offline Whisper if installed.
      </p>
      {config && onLiveStt && (
        <label className="flex items-start gap-2 text-xs">
          <input
            type="checkbox"
            className="mt-0.5"
            checked={config.live_stt}
            onChange={(e) => onLiveStt(e.target.checked)}
          />
          <span>
            <span className="font-medium">Live captions (faster answers)</span>
            <span className="block text-[11px] text-neutral-500">
              Streams the meeting audio to Deepgram while you're listening, so questions appear about 1–2 s
              sooner. Uses a little more Deepgram credit. Applies from the next Start Interview.
              {config.live_stt_active ? " Active now." : ""}
            </span>
          </span>
        </label>
      )}

      <h3 className="pt-1 text-[11px] font-semibold uppercase tracking-wide text-neutral-500">AI answer keys</h3>
      {AI.map((p) => (
        <KeyRow
          key={p.id}
          {...p}
          saved={config?.keys[p.id] ?? false}
          status={engineNote(p.id)}
          onSave={(k) => onSaveKey(p.id, k)}
          onDelete={() => onDeleteKey(p.id)}
        />
      ))}
      <p className="text-[11px] text-neutral-500">
        Scoring and answers: Mistral first, then Groq, then Claude. All keys are stored in the macOS Keychain
        and never shown again.
      </p>

      {onLoadProfile && onSaveProfile && (
        <>
          <h3 className="pt-1 text-[11px] font-semibold uppercase tracking-wide text-neutral-500">About you</h3>
          <AboutYou profile={profile} onLoad={onLoadProfile} onSave={onSaveProfile} />
        </>
      )}

      <h3 className="pt-1 text-[11px] font-semibold uppercase tracking-wide text-neutral-500">Audio sources</h3>
      {config?.audio_error && <p className="text-xs text-amber-700 dark:text-amber-300">{config.audio_error}</p>}
      <label className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={settings.sources.you.enabled}
            onChange={(e) => setSource("you", { enabled: e.target.checked })}
          />
          Microphone (You)
        </span>
        {deviceSelect("you", "Microphone")}
      </label>
      <label className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={settings.sources.meeting.enabled}
            onChange={(e) => setSource("meeting", { enabled: e.target.checked })}
          />
          Meeting audio
        </span>
        {deviceSelect("meeting", "Meeting audio")}
      </label>
      <p className="text-[11px] text-neutral-500">
        Meeting audio comes from BlackHole 2ch: set the meeting app's speaker to your “Speakers + Coach”
        device. Use headphones so the microphone doesn't pick up the meeting a second time.
      </p>

      <h3 className="pt-1 text-[11px] font-semibold uppercase tracking-wide text-neutral-500">Window</h3>
      <label className="flex items-center justify-between gap-2">
        <span>Theme</span>
        <select
          value={settings.theme}
          onChange={(e) => onChange({ ...settings, theme: e.target.value as Theme })}
          className="rounded border border-neutral-300 bg-transparent px-1 py-0.5 dark:border-neutral-600"
        >
          <option value="system">System</option>
          <option value="light">Light</option>
          <option value="dark">Dark</option>
        </select>
      </label>
      <label className="flex items-center justify-between gap-2">
        <span>Text size: {settings.fontSize}px</span>
        <input
          type="range"
          min={12}
          max={20}
          value={settings.fontSize}
          onChange={(e) => onChange({ ...settings, fontSize: Number(e.target.value) })}
        />
      </label>
      <label className="flex items-center justify-between gap-2">
        <span>Transparency: {Math.round((1 - settings.opacity) * 100)}%</span>
        <input
          type="range"
          aria-label="Transparency"
          min={0}
          max={Math.round((1 - MIN_OPACITY) * 100)}
          step={5}
          value={Math.round((1 - settings.opacity) * 100)}
          onChange={(e) => onChange({ ...settings, opacity: clampOpacity(1 - Number(e.target.value) / 100) })}
        />
      </label>
      <label className="flex items-center justify-between gap-2">
        <span>Blur behind window</span>
        <input
          type="checkbox"
          checked={settings.blur}
          onChange={(e) => onChange({ ...settings, blur: e.target.checked })}
        />
      </label>
      <label className="flex items-center justify-between gap-2">
        <span>Keep window on top</span>
        <input
          type="checkbox"
          checked={settings.alwaysOnTop}
          onChange={(e) => onChange({ ...settings, alwaysOnTop: e.target.checked })}
        />
      </label>
      <button type="button" onClick={onClose} className="text-xs font-medium text-blue-600">
        Done
      </button>
    </div>
  );
}
