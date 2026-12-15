import { useEffect, useRef, useState } from "react";
import { ControlBar } from "./components/ControlBar";
import { ModeTabs } from "./components/ModeTabs";
import { AnswerPane, TranscriptPane } from "./components/Panes";
import { SettingsPanel } from "./components/SettingsPanel";
import { useBackend } from "./hooks/useBackend";
import { onShortcut, setAlwaysOnTop, setWindowBlur } from "./lib/platform";
import { displaySeconds, toggleAction } from "./lib/protocol";
import { HALO_BELOW, loadSettings, paneBacking, resolveDark, saveSettings, type UiSettings } from "./lib/settings";

const STATUS_TEXT: Record<string, string> = {
  connecting: "Connecting to backend…",
  open: "Connected",
  closed: "Backend disconnected — retrying",
  unauthorized: "Backend rejected the session token",
  unavailable: "Backend not available",
};

export default function App() {
  const { status, session, receivedAt, lastError, control, setMode } = useBackend();
  const [now, setNow] = useState(() => performance.now());
  const [settings, setSettings] = useState<UiSettings>(() => loadSettings());
  const [showSettings, setShowSettings] = useState(false);
  const [prefersDark, setPrefersDark] = useState(
    () => window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false,
  );

  // Latest session state for the shortcut handler, without re-subscribing.
  const stateRef = useRef(session?.state ?? "idle");
  stateRef.current = session?.state ?? "idle";

  useEffect(() => {
    let unlisten: (() => void) | undefined;
    onShortcut((action) => {
      control(action === "stop" ? "stop" : toggleAction(stateRef.current));
    }).then((fn) => (unlisten = fn));
    return () => unlisten?.();
  }, [control]);

  useEffect(() => {
    const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
    if (!mq) return;
    const onChange = (e: MediaQueryListEvent) => setPrefersDark(e.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    saveSettings(settings);
    document.documentElement.classList.toggle("dark", resolveDark(settings.theme, prefersDark));
    document.documentElement.style.fontSize = `${settings.fontSize}px`;
    document.documentElement.style.setProperty("--ic-alpha", String(settings.opacity));
    document.documentElement.style.setProperty("--ic-alpha-pane", String(paneBacking(settings.opacity)));
  }, [settings, prefersDark]);

  useEffect(() => {
    setAlwaysOnTop(settings.alwaysOnTop).catch(() => {});
  }, [settings.alwaysOnTop]);

  useEffect(() => {
    setWindowBlur(settings.blur).catch(() => {});
  }, [settings.blur]);

  // Tick once a second only while capturing, so an idle window costs no CPU.
  useEffect(() => {
    if (!session?.capturing) return;
    const id = window.setInterval(() => setNow(performance.now()), 1000);
    return () => window.clearInterval(id);
  }, [session?.capturing]);

  const connected = status === "open";

  return (
    <div
      className={`ic-surface flex h-full flex-col gap-2 p-3 text-neutral-900 dark:text-neutral-100 ${
        settings.opacity < HALO_BELOW ? "ic-halo" : ""
      }`}
    >
      <header className="flex items-center gap-2">
        <h1 className="text-sm font-semibold">Interview Coach</h1>
        <span className="text-[11px] text-neutral-500">{STATUS_TEXT[status] ?? status}</span>
        <button
          type="button"
          aria-label="Settings"
          onClick={() => setShowSettings((v) => !v)}
          className="ml-auto rounded px-1.5 text-neutral-500 hover:bg-neutral-200 dark:hover:bg-neutral-800"
        >
          ⚙︎
        </button>
      </header>

      {showSettings && (
        <SettingsPanel settings={settings} onChange={setSettings} onClose={() => setShowSettings(false)} />
      )}

      <ControlBar
        state={session?.state ?? null}
        activeSeconds={displaySeconds(session, receivedAt, Math.max(now, receivedAt))}
        connected={connected}
        onAction={control}
      />
      <ModeTabs mode={session?.mode ?? "short"} disabled={!connected} onChange={setMode} />

      {lastError && (
        <p role="alert" className="rounded bg-amber-100 px-2 py-1 text-xs text-amber-900 dark:bg-amber-900/40 dark:text-amber-200">
          {lastError}
        </p>
      )}

      <TranscriptPane />
      <AnswerPane />

      <footer className="text-[10px] leading-snug text-neutral-500">
        ⌘⇧Space start/pause · ⌘⇧X stop · ⌘⇧H show/hide. This window is visible when you share
        your screen; use it for practice or where AI help is permitted.
      </footer>
    </div>
  );
}
