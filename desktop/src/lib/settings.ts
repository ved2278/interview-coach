// Small per-device UI preferences, kept in localStorage (never secrets).

export type Theme = "system" | "light" | "dark";

export interface UiSettings {
  theme: Theme;
  fontSize: number; // px
  alwaysOnTop: boolean;
}

export const DEFAULT_SETTINGS: UiSettings = { theme: "system", fontSize: 14, alwaysOnTop: true };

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

export function resolveDark(theme: Theme, prefersDark: boolean): boolean {
  return theme === "dark" || (theme === "system" && prefersDark);
}
