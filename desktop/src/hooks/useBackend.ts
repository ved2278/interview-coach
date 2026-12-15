import { useCallback, useEffect, useRef, useState } from "react";
import { BackendClient, type ConnectionStatus } from "../lib/client";
import { getBackendEndpoint, setCaptureIndicator } from "../lib/platform";
import type {
  AnswerMode,
  ConfigMessage,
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
            if (s === "open") {
              // Push this window's audio-source choice, then read keys/devices.
              client.send({ type: "set_sources", sources: sourcesRef.current });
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
      send({ type: "set_sources", sources });
    },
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
  };
}
