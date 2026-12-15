import { fireEvent, render, screen } from "@testing-library/react";
import { ControlBar } from "../components/ControlBar";
import { ModeTabs } from "../components/ModeTabs";
import { clampFont, DEFAULT_SETTINGS, loadSettings, resolveDark } from "../lib/settings";

function buttons() {
  return Object.fromEntries(
    screen.getAllByRole("button").map((b) => [b.textContent, (b as HTMLButtonElement).disabled]),
  );
}

describe("ControlBar", () => {
  it("idle: only Start is enabled", () => {
    render(<ControlBar state="idle" activeSeconds={0} connected onAction={() => {}} />);
    expect(buttons()).toEqual({ Start: false, Pause: true, Stop: true });
    expect(screen.getByRole("status")).toHaveAccessibleName("Not capturing");
  });

  it("running: Pause and Stop, capture indicator on", () => {
    const onAction = vi.fn();
    render(<ControlBar state="running" activeSeconds={61} connected onAction={onAction} />);
    expect(buttons()).toEqual({ Start: true, Pause: false, Stop: false });
    expect(screen.getByRole("status")).toHaveAccessibleName("Capturing");
    expect(screen.getByText("01:01")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Pause"));
    expect(onAction).toHaveBeenCalledWith("pause");
  });

  it("paused: shows Resume instead of Pause", () => {
    render(<ControlBar state="paused" activeSeconds={0} connected onAction={() => {}} />);
    expect(buttons()).toEqual({ Start: true, Resume: false, Stop: false });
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
