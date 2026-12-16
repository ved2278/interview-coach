import { fireEvent, render, screen } from "@testing-library/react";
import { ChatView } from "../components/ChatView";
import { SettingsPanel } from "../components/SettingsPanel";
import { DEFAULT_SETTINGS } from "../lib/settings";
import { captionText, parseServerMessage, type ConfigMessage, type TranscriptMessage } from "../lib/protocol";

const line = (text: string, at: number, source: "meeting" | "you" = "meeting"): TranscriptMessage => ({
  type: "transcript", source, text, engine: "deepgram-live", at, duration: 2,
});

describe("live caption", () => {
  it("parses caption events", () => {
    expect(parseServerMessage('{"type":"caption","source":"meeting","text":"How would you"}')).toEqual({
      type: "caption", source: "meeting", text: "How would you",
    });
    expect(parseServerMessage('{"type":"caption","source":"zoom","text":"x"}')).toBeNull();
  });

  it("shows live words while they are fresh, then the finished sentence", () => {
    const now = 1000;
    expect(captionText({ text: "How would you roll", at: now - 1 }, [], now)).toBe("How would you roll");
    // too old: fall back to the last sentence heard
    expect(captionText({ text: "old words", at: now - 10 }, [line("Tell me about pods", now - 3)], now)).toBe(
      "Tell me about pods",
    );
    // the final sentence for those words arrived: show it instead
    expect(
      captionText({ text: "How would you roll", at: now - 1 }, [line("How would you roll back an upgrade?", now - 2.5)], now),
    ).toBe("How would you roll back an upgrade?");
    expect(captionText(null, [], now)).toBe("");
  });

  it("has an Answer button that answers what the caption shows", () => {
    const onAnswerCaption = vi.fn();
    const base = {
      messages: [], connected: true, levels: { you: -120, meeting: -120 }, analyzing: false,
      onSend: () => {}, onStop: () => {}, onClear: () => {}, onAnalyzeScreen: () => {}, onAnswerCaption,
    };
    const { rerender } = render(<ChatView {...base} capturing caption="so how do you size node pools" />);
    fireEvent.click(screen.getByRole("button", { name: "Answer" }));
    expect(onAnswerCaption).toHaveBeenCalledWith("so how do you size node pools");
    rerender(<ChatView {...base} capturing caption="" />);
    expect(screen.queryByRole("button", { name: "Answer" })).toBeNull();
    rerender(<ChatView {...base} capturing={false} caption="x" />);
    expect(screen.queryByRole("button", { name: "Answer" })).toBeNull();
  });
});

describe("Live captions setting", () => {
  it("toggles streaming and says when it is active", () => {
    const onLiveStt = vi.fn();
    const config: ConfigMessage = {
      type: "config",
      keys: { deepgram: true, groq: false, mistral: true, anthropic: false },
      engines: [], llm: [], devices: [], audio_error: null, sources: DEFAULT_SETTINGS.sources,
      live_stt: true, live_stt_active: true,
    };
    render(
      <SettingsPanel settings={DEFAULT_SETTINGS} onChange={() => {}} onClose={() => {}} config={config}
        onSaveKey={() => {}} onDeleteKey={() => {}} onLiveStt={onLiveStt} />,
    );
    const box = screen.getByRole("checkbox", { name: /Live captions/ });
    expect(box).toBeChecked();
    expect(screen.getByText(/Active now/)).toBeInTheDocument();
    fireEvent.click(box);
    expect(onLiveStt).toHaveBeenCalledWith(false);
  });
});
