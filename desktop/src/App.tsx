import { useEffect, useRef, useState } from "react";
import { ChatView } from "./components/ChatView";
import { ControlBar } from "./components/ControlBar";
import { ModeTabs } from "./components/ModeTabs";
import { SettingsPanel } from "./components/SettingsPanel";
import { useBackend } from "./hooks/useBackend";
import { onShortcut, setAlwaysOnTop, setWindowBlur } from "./lib/platform";
import { answerFromTranscript, captionText, displaySeconds, toggleAction } from "./lib/protocol";
import { HALO_BELOW, loadSettings, paneBacking, resolveDark, saveSettings, type UiSettings } from "./lib/settings";

const STATUS_TEXT: Record<string, string> = {
  connecting: "Connecting to backend…",
  open: "Connected",
  closed: "Backend disconnected — retrying",
  unauthorized: "Backend rejected the session token",
  unavailable: "Backend not available",
};

export function setupHint(keys: Record<string, boolean>): string | null {
  const speech = keys.deepgram || keys.groq;
  const ai = keys.mistral || keys.groq || keys.anthropic;
  if (!speech && !ai) return "Add free Deepgram and Mistral keys in ⚙︎ Settings to hear questions and answer them.";
  if (!speech) return "Add a free Deepgram or Groq key in ⚙︎ Settings to turn speech into text.";
  if (!ai) return "Add a free Mistral or Groq key in ⚙︎ Settings to get AI answers.";
  return null;
}

export default function App() {
  const [settings, setSettings] = useState<UiSettings>(() => loadSettings());
  const backend = useBackend(settings.sources);
  const { status, session, receivedAt, notice, control, setMode } = backend;
  const [now, setNow] = useState(() => performance.now());
  const [showSettings, setShowSettings] = useState(false);
  const [prefersDark, setPrefersDark] = useState(
    () => window.matchMedia?.("(prefers-color-scheme: dark)").matches ?? false,
  );

  // Latest session state for the shortcut handler, without re-subscribing.
  const stateRef = useRef(session?.state ?? "idle");
  stateRef.current = session?.state ?? "idle";
  const solveRef = useRef(backend.solveScreen);
  solveRef.current = backend.solveScreen;

  useEffect(() => {
    let unlisten: (() => void) | undefined;
    onShortcut((action) => {
      if (action === "solve") solveRef.current();
      else control(action === "stop" ? "stop" : toggleAction(stateRef.current));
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

  // Send audio-source changes to the backend (the initial value goes on connect).
  const firstSources = useRef(true);
  const { setSources } = backend;
  useEffect(() => {
    if (firstSources.current) {
      firstSources.current = false;
      return;
    }
    setSources(settings.sources);
  }, [settings.sources, setSources]);

  // Tick once a second only while capturing, so an idle window costs no CPU.
  useEffect(() => {
    if (!session?.capturing) return;
    const id = window.setInterval(() => setNow(performance.now()), 1000);
    return () => window.clearInterval(id);
  }, [session?.capturing]);

  const connected = status === "open";
  const capturing = session?.capturing ?? false;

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
        <SettingsPanel
          settings={settings}
          onChange={setSettings}
          onClose={() => setShowSettings(false)}
          config={backend.config}
          onSaveKey={backend.saveKey}
          onDeleteKey={backend.deleteKey}
          profile={backend.profile}
          onLoadProfile={backend.loadProfile}
          onSaveProfile={backend.saveProfile}
          onLiveStt={backend.setLiveStt}
        />
      )}

      <ControlBar
        state={session?.state ?? null}
        activeSeconds={displaySeconds(session, receivedAt, Math.max(now, receivedAt))}
        connected={connected}
        onAction={control}
      />
      <ModeTabs mode={session?.mode ?? "short"} disabled={!connected} onChange={setMode} />

      {notice && (
        <p
          role="alert"
          className={`flex items-start gap-2 rounded px-2 py-1 text-xs ${
            notice.kind === "error"
              ? "bg-red-100 text-red-900 dark:bg-red-900/40 dark:text-red-200"
              : "bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-200"
          }`}
        >
          <span className="flex-1">{notice.text}</span>
          <button type="button" aria-label="Dismiss" onClick={backend.dismissNotice} className="opacity-70">
            ×
          </button>
        </p>
      )}
      {connected && backend.config && setupHint(backend.config.keys) && (
        <p className="rounded bg-blue-50 px-2 py-1 text-xs text-blue-900 dark:bg-blue-900/30 dark:text-blue-200">
          {setupHint(backend.config.keys)}
        </p>
      )}

      <ChatView
        messages={backend.chat}
        connected={connected}
        capturing={capturing}
        levels={backend.levels}
        caption={capturing ? captionText(backend.interim, backend.lines, Date.now() / 1000) : ""}
        analyzing={backend.analyzing}
        onSend={backend.sendChat}
        onStop={backend.stopAnswer}
        onClear={backend.clearChat}
        onAnalyzeScreen={backend.analyzeScreen}
        onAnswerCaption={backend.askHeard}
        topics={backend.practice.topics}
        onPracticeNext={backend.practiceNext}
        onPracticeScore={backend.practiceScore}
        spokenSince={(at) => answerFromTranscript(backend.lines, at)}
        sessions={backend.sessions}
        openSession={backend.openSession}
        onLoadSessions={backend.loadSessions}
        onShowSession={backend.showSession}
        onDeleteSession={backend.deleteSession}
      />

      <footer className="text-[10px] leading-snug text-neutral-500">
        ⌘⇧Space start/pause · ⌘⇧X stop · ⌘⇧H show/hide. This window is visible when you share
        your screen; use it for practice or where AI help is permitted.
      </footer>
    </div>
  );
}
