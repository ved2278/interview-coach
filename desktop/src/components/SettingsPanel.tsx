import { clampOpacity, MIN_OPACITY, type Theme, type UiSettings } from "../lib/settings";

interface Props {
  settings: UiSettings;
  onChange: (next: UiSettings) => void;
  onClose: () => void;
}

export function SettingsPanel({ settings, onChange, onClose }: Props) {
  return (
    <div role="dialog" aria-label="Settings" className="ic-pane space-y-3 rounded-lg border border-neutral-200 p-3 text-sm dark:border-neutral-700">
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
          onChange={(e) =>
            onChange({ ...settings, opacity: clampOpacity(1 - Number(e.target.value) / 100) })
          }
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
      <p className="text-xs text-neutral-500">
        API keys are added in milestone 2 and stored in the macOS Keychain, not here.
      </p>
      <button type="button" onClick={onClose} className="text-xs font-medium text-blue-600">
        Done
      </button>
    </div>
  );
}
