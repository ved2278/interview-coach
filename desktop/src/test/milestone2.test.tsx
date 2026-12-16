import { fireEvent, render, screen } from "@testing-library/react";
import { TranscriptPane } from "../components/Panes";
import { SettingsPanel } from "../components/SettingsPanel";
import { appendLine, MAX_LINES } from "../hooks/useBackend";
import { clockTime, levelFraction, parseServerMessage, type ConfigMessage, type TranscriptMessage } from "../lib/protocol";
import { DEFAULT_SETTINGS, loadSettings } from "../lib/settings";

const line = (at: number, source: "you" | "meeting" = "you", text = "hello"): TranscriptMessage => ({
  type: "transcript",
  source,
  text,
  engine: "deepgram",
  at,
  duration: 1,
});

const config: ConfigMessage = {
  type: "config",
  keys: { deepgram: true, groq: false, mistral: false, anthropic: false },
  engines: [
    { name: "deepgram", configured: true, cooling_down_s: 0, last_error: null },
    { name: "groq", configured: false, cooling_down_s: 42, last_error: "Groq free-tier limit reached" },
  ],
  llm: [],
  devices: ["Built-in Microphone", "BlackHole 2ch"],
  audio_error: null,
  sources: DEFAULT_SETTINGS.sources,
  live_stt: true,
  live_stt_active: false,
};

describe("milestone 2 protocol", () => {
  it("parses transcript, level, config and notices; rejects bad ones", () => {
    expect(parseServerMessage(JSON.stringify(line(5, "meeting")))).toEqual(line(5, "meeting"));
    expect(parseServerMessage('{"type":"level","source":"you","db":-20}')).toEqual({ type: "level", source: "you", db: -20 });
    expect(parseServerMessage(JSON.stringify(config))).toEqual(config);
    expect(parseServerMessage('{"type":"warning","message":"w"}')).toEqual({ type: "warning", message: "w" });
    expect(parseServerMessage('{"type":"stt_error","message":"e"}')).toEqual({ type: "stt_error", message: "e" });
    expect(parseServerMessage('{"type":"level","source":"alien","db":1}')).toBeNull();
    expect(parseServerMessage(JSON.stringify({ ...line(1), source: "boss" }))).toBeNull();
    expect(parseServerMessage(JSON.stringify({ ...config, devices: [1] }))).toBeNull();
  });

  it("maps levels and formats clock time", () => {
    expect(levelFraction(-120)).toBe(0);
    expect(levelFraction(-35)).toBe(0.5);
    expect(levelFraction(0)).toBe(1);
    expect(clockTime(new Date(2026, 11, 16, 9, 5, 7).getTime() / 1000)).toBe("09:05:07");
  });

  it("orders lines by start time and caps memory", () => {
    const sorted = appendLine([line(10), line(30)], line(20, "meeting"));
    expect(sorted.map((l) => l.at)).toEqual([10, 20, 30]);
    let many: TranscriptMessage[] = [];
    for (let i = 0; i < MAX_LINES + 20; i++) many = appendLine(many, line(i));
    expect(many).toHaveLength(MAX_LINES);
    expect(many[0].at).toBe(20);
  });

  it("restores saved audio sources and ignores junk", () => {
    const saved = JSON.stringify({ sources: { you: { enabled: false, device: "USB Mic" }, meeting: { enabled: "x" } } });
    expect(loadSettings({ getItem: () => saved }).sources).toEqual({
      you: { enabled: false, device: "USB Mic" },
      meeting: { enabled: true, device: "BlackHole 2ch" },
    });
  });
});

describe("TranscriptPane", () => {
  it("shows the right empty state", () => {
    const levels = { you: -120, meeting: -120 };
    const { rerender } = render(<TranscriptPane lines={[]} capturing={false} levels={levels} onClear={() => {}} />);
    expect(screen.getByText(/Press Start/)).toBeInTheDocument();
    rerender(<TranscriptPane lines={[]} capturing levels={levels} onClear={() => {}} />);
    expect(screen.getByText(/Listening/)).toBeInTheDocument();
  });

  it("labels speakers, shows meters and clears", () => {
    const onClear = vi.fn();
    render(
      <TranscriptPane
        lines={[line(1, "meeting", "Tell me about AKS upgrades"), line(2, "you", "Sure")]}
        capturing
        levels={{ you: -35, meeting: -120 }}
        onClear={onClear}
      />,
    );
    const items = screen.getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Meeting");
    expect(items[0]).toHaveTextContent("Tell me about AKS upgrades");
    expect(items[1]).toHaveTextContent("You");
    expect(screen.getByRole("meter", { name: "You audio level" })).toHaveAttribute("aria-valuenow", "50");
    expect(screen.getByRole("meter", { name: "Meeting audio level" })).toHaveAttribute("aria-valuenow", "0");
    fireEvent.click(screen.getByText("Clear"));
    expect(onClear).toHaveBeenCalled();
  });
});

describe("SettingsPanel keys and sources", () => {
  function setup(settings = DEFAULT_SETTINGS) {
    const props = {
      settings,
      onChange: vi.fn(),
      onClose: () => {},
      config,
      onSaveKey: vi.fn(),
      onDeleteKey: vi.fn(),
    };
    render(<SettingsPanel {...props} />);
    return props;
  }

  it("saves a trimmed key, clears the field, never shows stored keys", () => {
    const p = setup();
    expect(screen.getByText("✓ saved in Keychain")).toBeInTheDocument();
    expect(screen.getAllByText("not set")).toHaveLength(3);
    expect(screen.getByText(/Groq free-tier limit reached \(retrying in 42s\)/)).toBeInTheDocument();
    const input = screen.getByLabelText("Groq API key") as HTMLInputElement;
    expect(input.type).toBe("password");
    fireEvent.change(input, { target: { value: "  gsk_abcdefghijklmnopqrstuvwxyz \n" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[1]);
    expect(p.onSaveKey).toHaveBeenCalledWith("groq", "gsk_abcdefghijklmnopqrstuvwxyz");
    expect(input.value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(p.onDeleteKey).toHaveBeenCalledWith("deepgram");
  });

  it("changes sources and flags a missing device", () => {
    const p = setup({ ...DEFAULT_SETTINGS, sources: { ...DEFAULT_SETTINGS.sources, meeting: { enabled: true, device: "Loopback" } } });
    expect(screen.getByRole("option", { name: "Loopback (not found)" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Meeting audio device"), { target: { value: "BlackHole 2ch" } });
    expect(p.onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ sources: expect.objectContaining({ meeting: { enabled: true, device: "BlackHole 2ch" } }) }),
    );
    fireEvent.click(screen.getByRole("checkbox", { name: /Microphone \(You\)/ }));
    expect(p.onChange).toHaveBeenLastCalledWith(
      expect.objectContaining({ sources: expect.objectContaining({ you: { enabled: false, device: null } }) }),
    );
  });
});
