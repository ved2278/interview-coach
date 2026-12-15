// Small per-device UI preferences, kept in localStorage (never secrets).

import type { SourcesConfig } from "./protocol";

export type Theme = "system" | "light" | "dark";

export interface UiSettings {
  theme: Theme;
  fontSize: number; // px
  alwaysOnTop: boolean;
  /** Window background opacity, 0.3 (most see-through) to 1 (solid). Controls stay solid. */
  opacity: number;
  /** Blur what is behind the window (macOS vibrancy) so text stays readable. */
  blur: boolean;
  /** Which audio to transcribe, and from which input device. */
  sources: SourcesConfig;
}

export const DEFAULT_SOURCES: SourcesConfig = {
  you: { enabled: true, device: null },
  meeting: { enabled: true, device: "BlackHole 2ch" },
};

export const MIN_OPACITY = 0.3;

export const DEFAULT_SETTINGS: UiSettings = {
  theme: "system",
  fontSize: 14,
  alwaysOnTop: true,
  opacity: 1,
  blur: true,
  sources: DEFAULT_SOURCES,
};

const KEY = "interview-coach.settings.v1";

export function loadSettings(storage: Pick<Storage, "getItem"> | undefined = globalThis.localStorage): UiSettings {
  try {
    const raw = storage?.getItem(KEY);
    if (!raw) return { ...DEFAULT_SETTINGS };
    const parsed = JSON.parse(raw) as Partial<UiSettings>;
    return {
      theme: ["system", "light", "dark"].includes(parsed.theme as string)
        ? (parsed.theme as Theme)
        : DEFAULT_SETTINGS.theme,
      fontSize: clampFont(Number(parsed.fontSize)),
      alwaysOnTop: typeof parsed.alwaysOnTop === "boolean" ? parsed.alwaysOnTop : DEFAULT_SETTINGS.alwaysOnTop,
      opacity: parsed.opacity === undefined ? DEFAULT_SETTINGS.opacity : clampOpacity(Number(parsed.opacity)),
      blur: typeof parsed.blur === "boolean" ? parsed.blur : DEFAULT_SETTINGS.blur,
      sources: parseSources(parsed.sources),
    };
  } catch {
    return { ...DEFAULT_SETTINGS };
  }
}

export function saveSettings(s: UiSettings, storage: Pick<Storage, "setItem"> | undefined = globalThis.localStorage): void {
  try {
    storage?.setItem(KEY, JSON.stringify(s));
  } catch {
    /* storage unavailable: settings just don't persist */
  }
}

export function clampFont(n: number): number {
  if (!Number.isFinite(n)) return DEFAULT_SETTINGS.fontSize;
  return Math.min(20, Math.max(12, Math.round(n)));
}

/** Keeps the window from becoming invisible: never below MIN_OPACITY. */
export function clampOpacity(n: number): number {
  if (!Number.isFinite(n)) return DEFAULT_SETTINGS.opacity;
  return Math.min(1, Math.max(MIN_OPACITY, Math.round(n * 100) / 100));
}

/** Below this opacity, text gets a soft halo so it stays readable over busy backgrounds. */
export const HALO_BELOW = 0.75;

export function resolveDark(theme: Theme, prefersDark: boolean): boolean {
  return theme === "dark" || (theme === "system" && prefersDark);
}

/**
 * Extra backing for text panes, layered on top of the window background, so the
 * combined coverage is halfway between the window's and fully solid.
 * Window 1 → 0 (no change to the solid look); 0.6 → 0.5 (≈0.8 total); 0.3 → 0.5 (≈0.65 total).
 */
export function paneBacking(opacity: number): number {
  if (opacity >= 1) return 0;
  return 0.5;
}

function parseSources(v: unknown): SourcesConfig {
  const out: SourcesConfig = {
    you: { ...DEFAULT_SOURCES.you },
    meeting: { ...DEFAULT_SOURCES.meeting },
  };
  if (typeof v !== "object" || v === null) return out;
  for (const label of ["you", "meeting"] as const) {
    const item = (v as Record<string, unknown>)[label] as Record<string, unknown> | undefined;
    if (!item) continue;
    if (typeof item.enabled === "boolean") out[label].enabled = item.enabled;
    if (item.device === null || typeof item.device === "string") out[label].device = item.device as string | null;
  }
  return out;
}
