import { useCallback, useEffect, useRef, useState } from "react";
import { BackendClient, type ConnectionStatus } from "../lib/client";
import { getBackendEndpoint, setCaptureIndicator } from "../lib/platform";
import type { AnswerMode, ControlAction, StateMessage } from "../lib/protocol";

export interface BackendView {
  status: ConnectionStatus | "unavailable";
  session: StateMessage | null;
  /** performance.now() when the latest state message arrived, for a local ticking timer. */
  receivedAt: number;
  lastError: string | null;
  control: (action: ControlAction) => void;
  setMode: (mode: AnswerMode) => void;
}

export function useBackend(): BackendView {
  const [status, setStatus] = useState<BackendView["status"]>("connecting");
  const [session, setSession] = useState<StateMessage | null>(null);
  const [receivedAt, setReceivedAt] = useState(0);
  const [lastError, setLastError] = useState<string | null>(null);
  const clientRef = useRef<BackendClient | null>(null);

  useEffect(() => {
    let cancelled = false;
    getBackendEndpoint()
      .then((endpoint) => {
        if (cancelled) return;
        const client = new BackendClient(endpoint, {
          onStatus: setStatus,
          onMessage: (msg) => {
            if (msg.type === "state") {
              setSession(msg);
              setReceivedAt(performance.now());
              setLastError(null);
            } else if (msg.type === "error") {
              setLastError(msg.message);
            }
          },
        });
        clientRef.current = client;
        client.connect();
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setStatus("unavailable");
        setLastError(err instanceof Error ? err.message : String(err));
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

  const control = useCallback((action: ControlAction) => {
    if (!clientRef.current?.send({ type: "control", action })) {
      setLastError("Not connected to the backend yet.");
    }
  }, []);

  const setMode = useCallback((mode: AnswerMode) => {
    clientRef.current?.send({ type: "set_mode", mode });
  }, []);

  return { status, session, receivedAt, lastError, control, setMode };
}
