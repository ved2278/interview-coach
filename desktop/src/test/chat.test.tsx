import { fireEvent, render, screen } from "@testing-library/react";
import { ChatView } from "../components/ChatView";
import { Markdown, parseBlocks } from "../lib/markdown";
import { applyChat, liveCaption, parseServerMessage, type ChatMessage } from "../lib/protocol";

const at = 1_700_000_000;
const levels = { you: -120, meeting: -120 };

function view(messages: ChatMessage[], props: Partial<Parameters<typeof ChatView>[0]> = {}) {
  const handlers = { onSend: vi.fn(), onStop: vi.fn(), onClear: vi.fn(), onAnalyzeScreen: vi.fn() };
  render(
    <ChatView
      messages={messages}
      connected
      capturing={false}
      levels={levels}
      caption=""
      analyzing={false}
      {...handlers}
      {...props}
    />,
  );
  return handlers;
}

describe("chat protocol", () => {
  it("builds a conversation from streamed events", () => {
    const events = [
      '{"type":"chat_message","id":1,"role":"interviewer","text":"Docker vs Kubernetes?","at":1}',
      '{"type":"chat_message","id":2,"role":"assistant","reply_to":1,"text":"","at":1,"status":"streaming"}',
      '{"type":"chat_delta","id":2,"text":"Docker builds "}',
      '{"type":"chat_delta","id":2,"text":"containers."}',
      '{"type":"chat_done","id":2,"text":"Docker builds containers.","status":"done","engine":"mistral","ms":1800}',
    ];
    let chat: ChatMessage[] = [];
    for (const e of events) chat = applyChat(chat, parseServerMessage(e)!);
    expect(chat).toHaveLength(2);
    expect(chat[1]).toMatchObject({ text: "Docker builds containers.", status: "done", engine: "mistral", ms: 1800 });
    // duplicate message ids are ignored (reconnect + history)
    expect(applyChat(chat, parseServerMessage(events[0])!)).toHaveLength(2);
  });

  it("keeps partial text on errors, titles screen cards, clears and restores history", () => {
    let chat: ChatMessage[] = [
      { id: 1, role: "screen", text: "1. Two Sum", at },
      { id: 2, role: "assistant", reply_to: 1, text: "", at, status: "streaming" },
    ];
    chat = applyChat(chat, parseServerMessage('{"type":"chat_done","id":2,"text":"Hash map.","status":"done","engine":"groq","ms":5,"title":"Two Sum","solution":{"code":"x = 1"}}')!);
    expect(chat[0].title).toBe("Two Sum");
    expect(chat[1].solution?.code).toBe("x = 1");
    chat = applyChat(chat, parseServerMessage('{"type":"chat_error","id":2,"message":"dropped","text":""}')!);
    expect(chat[1]).toMatchObject({ status: "error", error: "dropped", text: "Hash map." });
    expect(applyChat(chat, { type: "chat_cleared" })).toEqual([]);
    const hist = parseServerMessage(JSON.stringify({ type: "chat_history", messages: [chat[0], { bad: 1 }] }))!;
    expect(applyChat([], hist)).toHaveLength(1);
    expect(parseServerMessage('{"type":"chat_message","id":1,"role":"robot","text":"x","at":1}')).toBeNull();
  });

  it("live caption shows only a recent meeting line", () => {
    const lines = [
      { type: "transcript" as const, source: "meeting" as const, text: "so how would you scale", at: 100, engine: "x", duration: 2 },
      { type: "transcript" as const, source: "you" as const, text: "um", at: 105, engine: "x", duration: 1 },
    ];
    expect(liveCaption(lines, 104)).toBe("so how would you scale");
    expect(liveCaption(lines, 200)).toBe("");
  });
});

describe("Markdown", () => {
  it("parses paragraphs, lists and code (also an unfinished fence)", () => {
    const blocks = parseBlocks("Docker runs containers.\n\n**Key points**\n- image\n- container\n\n```bash\nkubectl get pods");
    expect(blocks.map((b) => b.kind)).toEqual(["p", "p", "ul", "code"]);
    expect(blocks[3]).toEqual({ kind: "code", lang: "bash", text: "kubectl get pods" });
  });

  it("renders bold, code and lists, never raw HTML", () => {
    render(<Markdown text={"Use **RBAC** and `kubectl auth can-i`.\n\n1. one\n2. two\n\n<img src=x onerror=alert(1)>"} />);
    expect(screen.getByText("RBAC").tagName).toBe("STRONG");
    expect(screen.getByText("kubectl auth can-i").tagName).toBe("CODE");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(document.querySelector("img")).toBeNull();
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  });
});

describe("ChatView", () => {
  const convo: ChatMessage[] = [
    { id: 1, role: "interviewer", text: "What is the difference between Docker and Kubernetes?", at },
    { id: 2, role: "assistant", reply_to: 1, text: "Docker builds containers.\n\n**Key points**\n- images", at, status: "done", engine: "mistral", ms: 2100 },
    { id: 3, role: "user", text: "Shorter please", at },
    { id: 4, role: "assistant", reply_to: 3, text: "Docker packages; Kubernetes runs", at, status: "streaming" },
  ];

  it("shows the whole interview as one conversation", () => {
    view(convo);
    expect(screen.getByText(/Interviewer ·/)).toBeInTheDocument();
    expect(screen.getByText("What is the difference between Docker and Kubernetes?")).toBeInTheDocument();
    expect(screen.getByText("Docker builds containers.")).toBeInTheDocument();
    expect(screen.getByText("Key points").tagName).toBe("STRONG");
    expect(screen.getByText("mistral · 2.1 s")).toBeInTheDocument();
    expect(screen.getByText(/You ·/)).toBeInTheDocument();
    expect(screen.getAllByLabelText("Answer")[1]).toHaveAttribute("aria-busy", "true");
  });

  it("stops a streaming answer", () => {
    const h = view(convo);
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(h.onStop).toHaveBeenCalledWith(4);
  });

  it("sends on Enter, not on Shift+Enter, and clears the box", () => {
    const h = view([]);
    const box = screen.getByLabelText("Ask or follow up") as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: "What is a pod?" } });
    fireEvent.keyDown(box, { key: "Enter", shiftKey: true });
    expect(h.onSend).not.toHaveBeenCalled();
    fireEvent.keyDown(box, { key: "Enter" });
    expect(h.onSend).toHaveBeenCalledWith("What is a pod?");
    expect(box.value).toBe("");
    fireEvent.change(box, { target: { value: "  " } });
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("has Analyze Screen beside the input and shows solution cards", () => {
    const h = view([
      { id: 1, role: "screen", text: "1. Two Sum", title: "Two Sum", at },
      {
        id: 2, role: "assistant", reply_to: 1, text: "One pass with a hash map.", at, status: "done", engine: "mistral",
        solution: { problem: "Indices adding to target.", language: "Python", extracted_code: "", code: "seen = {}", steps: ["walk once"], time_complexity: "O(n)", space_complexity: "O(n)", examples: [], edge_cases: [] },
      },
    ]);
    expect(screen.getByText(/From screen/)).toBeInTheDocument();
    expect(screen.getByText("Two Sum")).toBeInTheDocument();
    expect(screen.getByLabelText("Solution code")).toHaveTextContent("seen = {}");
    fireEvent.click(screen.getByRole("button", { name: "Analyze Screen" }));
    expect(h.onAnalyzeScreen).toHaveBeenCalled();
  });

  it("shows the live caption and empty states", () => {
    view([], { capturing: true, caption: "so how would you scale" });
    expect(screen.getByLabelText("Live caption")).toHaveTextContent("Hearing: “so how would you scale”");
    expect(screen.getByText(/Listening… the interviewer/)).toBeInTheDocument();
  });

  it("reports errors but keeps what was written", () => {
    view([{ id: 2, role: "assistant", text: "partial", at, status: "error", error: "Mistral network error" }]);
    expect(screen.getByText("partial")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Mistral network error");
  });
});
