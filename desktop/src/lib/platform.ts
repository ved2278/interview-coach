// Thin wrapper over the Tauri APIs so the UI also runs in a plain browser (npm run dev).

import type { BackendEndpoint } from "./client";

export type ShortcutAction = "toggle" | "stop" | "solve";

export function isTauri(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

/** Port and per-launch token of the backend that the desktop shell started. */
export async function getBackendEndpoint(): Promise<BackendEndpoint> {
  if (isTauri()) {
    const { invoke } = await import("@tauri-apps/api/core");
    return invoke<BackendEndpoint>("backend_info");
  }
  const port = Number(import.meta.env.VITE_IC_PORT ?? 8765);
  const token = String(import.meta.env.VITE_IC_TOKEN ?? "");
  if (!token) {
    throw new Error("Browser mode: set VITE_IC_TOKEN in desktop/.env.local (see .env.example).");
  }
  return { port, token };
}

/** Shows or clears the capture dot next to the menu-bar icon. */
export async function setCaptureIndicator(active: boolean): Promise<void> {
  if (!isTauri()) return;
  const { invoke } = await import("@tauri-apps/api/core");
  await invoke("set_capture_indicator", { active });
}

export async function setAlwaysOnTop(on: boolean): Promise<void> {
  if (!isTauri()) return;
  const { getCurrentWindow } = await import("@tauri-apps/api/window");
  await getCurrentWindow().setAlwaysOnTop(on);
}

/** Subscribes to global-shortcut events emitted by the Rust side. Returns an unsubscribe fn. */
export async function onShortcut(handler: (action: ShortcutAction) => void): Promise<() => void> {
  if (!isTauri()) return () => {};
  const { listen } = await import("@tauri-apps/api/event");
  return listen<ShortcutAction>("shortcut", (e) => handler(e.payload));
}

/** Turns the macOS blur-behind-window effect on or off (no-op in a browser). */
export async function setWindowBlur(on: boolean): Promise<void> {
  if (!isTauri()) return;
  const { getCurrentWindow, Effect, EffectState } = await import("@tauri-apps/api/window");
  const win = getCurrentWindow();
  if (on) {
    await win.setEffects({ effects: [Effect.HudWindow], state: EffectState.Active });
  } else {
    await win.clearEffects();
  }
}
