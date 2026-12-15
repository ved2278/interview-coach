import { allowedActions, displaySeconds, formatDuration, parseServerMessage, toggleAction } from "../lib/protocol";

describe("parseServerMessage", () => {
  it("accepts a valid state frame", () => {
    const msg = parseServerMessage(
      JSON.stringify({ type: "state", state: "running", mode: "coding", capturing: true, active_seconds: 3.5 }),
    );
    expect(msg).toEqual({ type: "state", state: "running", mode: "coding", capturing: true, active_seconds: 3.5 });
  });

  it.each([
    "not json",
    "null",
    "[]",
    JSON.stringify({ type: "state", state: "flying", mode: "short", capturing: false, active_seconds: 0 }),
    JSON.stringify({ type: "state", state: "idle", mode: "essay", capturing: false, active_seconds: 0 }),
    JSON.stringify({ type: "state", state: "idle", mode: "short", capturing: "no", active_seconds: 0 }),
    JSON.stringify({ type: "error" }),
    JSON.stringify({ type: "surprise" }),
  ])("rejects malformed frame %s", (raw) => {
    expect(parseServerMessage(raw)).toBeNull();
  });

  it("passes errors and pongs through", () => {
    expect(parseServerMessage('{"type":"error","message":"x"}')).toEqual({ type: "error", message: "x" });
    expect(parseServerMessage('{"type":"pong"}')).toEqual({ type: "pong" });
  });
});

describe("session rules", () => {
  it("matches the backend transition table", () => {
    expect(allowedActions("idle")).toEqual(["start"]);
    expect(allowedActions("stopped")).toEqual(["start"]);
    expect(allowedActions("running")).toEqual(["pause", "stop"]);
    expect(allowedActions("paused")).toEqual(["resume", "stop"]);
  });

  it("toggle shortcut picks the right action", () => {
    expect(toggleAction("idle")).toBe("start");
    expect(toggleAction("stopped")).toBe("start");
    expect(toggleAction("running")).toBe("pause");
    expect(toggleAction("paused")).toBe("resume");
  });

  it("formats durations", () => {
    expect(formatDuration(0)).toBe("00:00");
    expect(formatDuration(65.9)).toBe("01:05");
    expect(formatDuration(3725)).toBe("1:02:05");
    expect(formatDuration(-4)).toBe("00:00");
  });
});

describe("displaySeconds", () => {
  it("adds local elapsed time only while capturing", () => {
    expect(displaySeconds(null, 0, 5000)).toBe(0);
    expect(displaySeconds({ active_seconds: 10, capturing: true }, 1000, 4000)).toBe(13);
    expect(displaySeconds({ active_seconds: 10, capturing: false }, 1000, 4000)).toBe(10);
    expect(displaySeconds({ active_seconds: 10, capturing: true }, 4000, 1000)).toBe(10);
  });
});
