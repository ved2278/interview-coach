import { fireEvent, render, screen, within } from "@testing-library/react";
import { ChatView } from "../components/ChatView";
import { SettingsPanel } from "../components/SettingsPanel";
import { DEFAULT_SETTINGS } from "../lib/settings";
import { applyChat, parseServerMessage, pendingPractice, type ChatMessage } from "../lib/protocol";

const at = 1_700_000_000;
const levels = { you: -120, meeting: -120 };
const topics = [{ id: "kubernetes", name: "Kubernetes", count: 8 }];

function view(messages: ChatMessage[], props: Partial<Parameters<typeof ChatView>[0]> = {}) {
  const h = {
    onSend: vi.fn(),
    onStop: vi.fn(),
    onClear: vi.fn(),
    onAnalyzeScreen: vi.fn(),
    onPracticeNext: vi.fn(),
    onPracticeScore: vi.fn(),
    onLoadSessions: vi.fn(),
    onShowSession: vi.fn(),
    onDeleteSession: vi.fn(),
  };
  const utils = render(
    <ChatView
      messages={messages}
      connected
      capturing={false}
      levels={levels}
      caption=""
      analyzing={false}
      topics={topics}
      spokenSince={() => "I would run kubectl describe pod first."}
      {...h}
      {...props}
    />,
  );
  return { h, ...utils };
}

const practiceQ: ChatMessage = {
  id: 5,
  role: "practice",
  text: "How do you debug a CrashLoopBackOff?",
  at,
  practice: { id: "k8s-01", topic: "kubernetes", topic_name: "Kubernetes", level: "mid" },
};

describe("practice in the chat", () => {
  it("asks a question with the chosen topic and level", () => {
    const { h } = view([]);
    fireEvent.click(screen.getByRole("button", { name: "Practice" }));
    fireEvent.change(screen.getByLabelText("Topic"), { target: { value: "kubernetes" } });
    fireEvent.change(screen.getByLabelText("Level"), { target: { value: "senior" } });
    fireEvent.click(screen.getByRole("button", { name: "New question" }));
    expect(h.onPracticeNext).toHaveBeenCalledWith("kubernetes", "senior");
    expect(screen.getByRole("button", { name: "Score answer" })).toBeDisabled();
  });

  it("scores the spoken answer, or a typed one with Enter", () => {
    const { h } = view([practiceQ]);
    expect(screen.getByText(/Practice · Kubernetes · mid/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Practice" }));
    fireEvent.click(screen.getByRole("button", { name: "Score answer" }));
    expect(h.onPracticeScore).toHaveBeenCalledWith(5, "I would run kubectl describe pod first.");
    const box = screen.getByPlaceholderText("Type your answer, then Enter to score…");
    fireEvent.change(box, { target: { value: "Check the logs with --previous" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(h.onPracticeScore).toHaveBeenLastCalledWith(5, "Check the logs with --previous");
    expect(h.onSend).not.toHaveBeenCalled();
  });

  it("shows the score card and knows when a question is answered", () => {
    const answered: ChatMessage[] = [
      practiceQ,
      { id: 6, role: "user", text: "Check logs", at, practice: { answer_to: 5 } },
      {
        id: 7, role: "assistant", reply_to: 6, text: "Good start.", at, status: "done", engine: "mistral",
        score: { score: 7, covered: ["logs --previous"], missed: ["OOMKilled"], feedback: "Good start.", model_answer: "Use `kubectl describe`." },
      },
    ];
    expect(pendingPractice([practiceQ])?.id).toBe(5);
    expect(pendingPractice(answered)).toBeNull();
    view(answered);
    expect(screen.getByText("7/10")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Covered" })).toHaveTextContent("logs --previous");
    expect(screen.getByRole("list", { name: "Missed" })).toHaveTextContent("OOMKilled");
    expect(screen.getByText(/Your answer/)).toBeInTheDocument();
  });
});

describe("interview history", () => {
  const sessions = {
    type: "sessions" as const,
    current: 2,
    sessions: [
      { id: 2, started: at, updated: at, title: "What is a pod?", questions: 3 },
      { id: 1, started: at - 86400, updated: at - 86000, title: "Terraform state", questions: 1 },
    ],
    practice: [{ topic: "kubernetes", count: 4, average: 7.25 }],
  };

  it("lists interviews and practice averages; deletes with a confirm step", () => {
    const { h } = view([], { sessions });
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    expect(h.onLoadSessions).toHaveBeenCalled();
    expect(screen.getByText("What is a pod?")).toBeInTheDocument();
    expect(screen.getByText(/3 messages · current/)).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Practice averages" })).toHaveTextContent("Kubernetes7.3/10 · 4");
    fireEvent.click(screen.getByRole("button", { name: "Delete Terraform state" }));
    expect(h.onDeleteSession).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Confirm delete" }));
    expect(h.onDeleteSession).toHaveBeenCalledWith(1);
    fireEvent.click(screen.getByRole("button", { name: "Delete all" }));
    fireEvent.click(screen.getByRole("button", { name: /Confirm: delete every/ }));
    expect(h.onDeleteSession).toHaveBeenLastCalledWith();
    fireEvent.click(screen.getByText("Terraform state"));
    expect(h.onShowSession).toHaveBeenCalledWith(1);
  });

  it("opens a past interview with its full transcript", () => {
    const openSession = {
      id: 1, started: at, updated: at, title: "Terraform state",
      messages: [
        { id: 1, role: "interviewer" as const, text: "How do you protect Terraform state?", at },
        { id: 2, role: "assistant" as const, text: "Remote backend with encryption.", at, status: "done" as const, engine: "groq" },
      ],
      transcript: [
        { at, source: "meeting", text: "How do you protect Terraform state?" },
        { at: at + 5, source: "you", text: "I use a remote backend." },
      ],
    };
    const { h } = view([], { sessions, openSession });
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    expect(screen.getByText("Remote backend with encryption.")).toBeInTheDocument();
    expect(screen.getByText("Full transcript (2 lines)")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Full transcript" })).toHaveTextContent("I use a remote backend.");
    fireEvent.click(screen.getByRole("button", { name: "← All interviews" }));
    expect(h.onShowSession).toHaveBeenCalledWith(null);
  });
});

describe("protocol: sessions, profile, scores", () => {
  it("parses and applies", () => {
    expect(parseServerMessage('{"type":"profile","resume":"Ved","job":"SRE"}')).toEqual({ type: "profile", resume: "Ved", job: "SRE" });
    const s = parseServerMessage('{"type":"sessions","sessions":[{"id":1,"started":1,"updated":2,"title":"t","questions":2},{"id":"x"}],"current":null,"practice":[]}');
    expect(s && s.type === "sessions" && s.sessions).toHaveLength(1);
    const chat = applyChat(
      [{ id: 2, role: "assistant", text: "", at, status: "streaming" }],
      parseServerMessage('{"type":"chat_done","id":2,"text":"ok","status":"done","engine":"m","ms":1,"score":{"score":6,"covered":["a"],"missed":[],"feedback":"ok","model_answer":"x"}}')!,
    );
    expect(chat[0].score?.score).toBe(6);
    const q = parseServerMessage('{"type":"chat_message","id":5,"role":"practice","text":"Q?","at":1,"practice":{"id":"k8s-01","topic":"kubernetes","level":"mid","junk":1}}');
    expect(q && q.type === "chat_message" && q.practice).toEqual({ id: "k8s-01", topic: "kubernetes", level: "mid" });
  });
});

describe("About you (Settings)", () => {
  it("loads, edits and saves the resume and job description", () => {
    const onLoad = vi.fn();
    const onSave = vi.fn();
    const props = {
      settings: DEFAULT_SETTINGS,
      onChange: () => {},
      onClose: () => {},
      config: null,
      onSaveKey: () => {},
      onDeleteKey: () => {},
      onLoadProfile: onLoad,
      onSaveProfile: onSave,
    };
    const { rerender } = render(<SettingsPanel {...props} profile={null} />);
    expect(onLoad).toHaveBeenCalled();
    rerender(<SettingsPanel {...props} profile={{ resume: "Ved, CKA", job: "" }} />);
    expect(screen.getByLabelText("Resume")).toHaveValue("Ved, CKA");
    fireEvent.change(screen.getByLabelText("Job description"), { target: { value: "Senior SRE" } });
    fireEvent.click(within(screen.getByRole("form", { name: "About you" })).getByRole("button", { name: "Save" }));
    expect(onSave).toHaveBeenCalledWith("Ved, CKA", "Senior SRE");
    expect(screen.getByText("Saved")).toBeInTheDocument();
    expect(screen.getByText(/Stored only on this Mac/)).toBeInTheDocument();
  });
});
