import { fireEvent, render, screen } from "@testing-library/react";
import { ControlBar } from "../components/ControlBar";
import { ModeTabs } from "../components/ModeTabs";
import { SettingsPanel } from "../components/SettingsPanel";
import { clampFont, clampOpacity, paneBacking, DEFAULT_SETTINGS, loadSettings, resolveDark } from "../lib/settings";

function buttons() {
  return Object.fromEntries(
    screen.getAllByRole("button").map((b) => [b.textContent, (b as HTMLButtonElement).disabled]),
  );
}

describe("ControlBar", () => {
  it("idle: only Start Interview is enabled", () => {
    render(<ControlBar state="idle" activeSeconds={0} connected onAction={() => {}} />);
    expect(buttons()).toEqual({ "Start Interview": false, Pause: true, Stop: true });
    expect(screen.getByRole("status")).toHaveAccessibleName("Not capturing");
  });

  it("running: Pause and Stop, capture indicator on", () => {
    const onAction = vi.fn();
    render(<ControlBar state="running" activeSeconds={61} connected onAction={onAction} />);
    expect(buttons()).toEqual({ "Start Interview": true, Pause: false, Stop: false });
    expect(screen.getByRole("status")).toHaveAccessibleName("Capturing");
    expect(screen.getByText("01:01")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Pause"));
    expect(onAction).toHaveBeenCalledWith("pause");
  });

  it("paused: shows Resume instead of Pause", () => {
    render(<ControlBar state="paused" activeSeconds={0} connected onAction={() => {}} />);
    expect(buttons()).toEqual({ "Start Interview": true, Resume: false, Stop: false });
  });

  it("disconnected: everything disabled", () => {
    render(<ControlBar state="running" activeSeconds={0} connected={false} onAction={() => {}} />);
    expect(Object.values(buttons()).every(Boolean)).toBe(true);
  });
});

describe("ModeTabs", () => {
  it("marks the selected mode and reports changes", () => {
    const onChange = vi.fn();
    render(<ModeTabs mode="detailed" disabled={false} onChange={onChange} />);
    expect(screen.getByRole("tab", { name: "Detailed" })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByRole("tab", { name: "Coding" }));
    expect(onChange).toHaveBeenCalledWith("coding");
  });
});

describe("settings", () => {
  it("falls back to defaults on bad or missing data", () => {
    expect(loadSettings({ getItem: () => null })).toEqual(DEFAULT_SETTINGS);
    expect(loadSettings({ getItem: () => "{oops" })).toEqual(DEFAULT_SETTINGS);
    expect(loadSettings({ getItem: () => '{"theme":"neon","fontSize":99,"alwaysOnTop":false}' })).toEqual({
      theme: "system",
      fontSize: 20,
      alwaysOnTop: false,
      opacity: 1,
      blur: true,
      sources: DEFAULT_SETTINGS.sources,
    });
    expect(loadSettings({ getItem: () => '{"opacity":0.05,"blur":false}' })).toMatchObject({
      opacity: 0.3,
      blur: false,
    });
    expect(loadSettings({ getItem: () => { throw new Error("blocked"); } })).toEqual(DEFAULT_SETTINGS);
  });

  it("clamps font size and resolves theme", () => {
    expect(clampFont(5)).toBe(12);
    expect(clampFont(NaN)).toBe(14);
    expect(resolveDark("system", true)).toBe(true);
    expect(resolveDark("light", true)).toBe(false);
    expect(resolveDark("dark", false)).toBe(true);
  });
});

describe("transparency", () => {
  it("defaults to a solid window, so the current look is unchanged", () => {
    expect(DEFAULT_SETTINGS.opacity).toBe(1);
  });

  it("adds pane backing only when the window is see-through", () => {
    expect(paneBacking(1)).toBe(0);
    expect(paneBacking(0.6)).toBe(0.5);
    expect(paneBacking(0.3)).toBe(0.5);
  });

  it("never lets the window become invisible", () => {
    expect(clampOpacity(0)).toBe(0.3);
    expect(clampOpacity(-1)).toBe(0.3);
    expect(clampOpacity(2)).toBe(1);
    expect(clampOpacity(0.555)).toBe(0.56);
    expect(clampOpacity(NaN)).toBe(1);
  });

  it("slider sets opacity and blur toggle works", () => {
    const onChange = vi.fn();
    render(
      <SettingsPanel
        settings={DEFAULT_SETTINGS}
        onChange={onChange}
        onClose={() => {}}
        config={null}
        onSaveKey={() => {}}
        onDeleteKey={() => {}}
      />,
    );
    const slider = screen.getByRole("slider", { name: "Transparency" });
    expect(slider).toHaveAttribute("max", "70");
    fireEvent.change(slider, { target: { value: "40" } });
    expect(onChange).toHaveBeenLastCalledWith({ ...DEFAULT_SETTINGS, opacity: 0.6 });
    fireEvent.click(screen.getByRole("checkbox", { name: "Blur behind window" }));
    expect(onChange).toHaveBeenLastCalledWith({ ...DEFAULT_SETTINGS, blur: false });
  });
});
