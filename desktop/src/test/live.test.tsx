import { render, screen } from "@testing-library/react";
import { PracticePane } from "../components/PracticePane";
import type { PracticeView } from "../hooks/useBackend";
import { applyLive, MAX_LIVE_CARDS, parseServerMessage, type LiveAnswerMessage, type LiveCard } from "../lib/protocol";

const q = (id: number, at = 100 + id) =>
  ({ type: "live_question", id, text: `Question ${id}?`, at }) as const;
const ans = (id: number): LiveAnswerMessage =>
  ({
    type: "live_answer",
    id,
    question: `How do you secure an AKS cluster (${id})?`,
    answer: "I use Entra ID with Kubernetes RBAC and a private API server.",
    key_points: ["Entra ID + RBAC", "network policies"],
    example: "```bash\naz aks update --enable-azure-rbac\n```",
    engine: "mistral",
  });

describe("live protocol", () => {
  it("parses live messages and rejects malformed ones", () => {
    expect(parseServerMessage(JSON.stringify(q(1)))).toEqual(q(1));
    expect(parseServerMessage(JSON.stringify(ans(1)))).toEqual(ans(1));
    expect(parseServerMessage('{"type":"live_error","id":1,"message":"x"}')).toEqual({ type: "live_error", id: 1, message: "x" });
    expect(parseServerMessage('{"type":"live_dismissed","id":2}')).toEqual({ type: "live_dismissed", id: 2 });
    expect(parseServerMessage('{"type":"live_question","id":"1","text":"x","at":1}')).toBeNull();
    expect(parseServerMessage('{"type":"live_answer","id":1}')).toBeNull();
  });

  it("tracks cards newest first through answer, error and dismissal", () => {
    let cards: LiveCard[] = [];
    cards = applyLive(cards, q(1));
    cards = applyLive(cards, q(2));
    cards = applyLive(cards, q(2)); // duplicate ignored
    expect(cards.map((c) => c.id)).toEqual([2, 1]);
    expect(cards[0].status).toBe("answering");
    cards = applyLive(cards, ans(1));
    expect(cards[1]).toMatchObject({ status: "ready", engine: "mistral", key_points: ["Entra ID + RBAC", "network policies"] });
    cards = applyLive(cards, { type: "live_error", id: 2, message: "AI scoring unavailable" });
    expect(cards[0]).toMatchObject({ status: "error", error: "AI scoring unavailable" });
    cards = applyLive(cards, { type: "live_dismissed", id: 2 });
    expect(cards.map((c) => c.id)).toEqual([1]);
    for (let i = 10; i < 30; i++) cards = applyLive(cards, q(i));
    expect(cards).toHaveLength(MAX_LIVE_CARDS);
  });
});

const practice: PracticeView = {
  topics: [],
  question: null,
  questionAt: 0,
  scoringId: null,
  score: null,
  scoreError: null,
  history: null,
};

function renderPane(live: LiveCard[], p: Partial<PracticeView> = {}) {
  return render(
    <PracticePane
      practice={{ ...practice, ...p }}
      live={live}
      connected
      mode="short"
      spokenAnswer=""
      onNext={() => {}}
      onScore={() => {}}
      onLoadHistory={() => {}}
      onDeleteHistory={() => {}}
    />,
  );
}

describe("live answers in the existing pane", () => {
  it("shows the detected question at once, then the answer, points and example", () => {
    const answering = applyLive([], q(1));
    const { rerender } = renderPane(answering);
    expect(screen.getByText("Question 1?")).toBeInTheDocument();
    expect(screen.getByText("Generating answer…")).toBeInTheDocument();
    rerender(
      <PracticePane
        practice={practice}
        live={applyLive(answering, ans(1))}
        connected
        mode="short"
        spokenAnswer=""
        onNext={() => {}}
        onScore={() => {}}
        onLoadHistory={() => {}}
        onDeleteHistory={() => {}}
      />,
    );
    expect(screen.getByText(/Entra ID with Kubernetes RBAC/)).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Key points" })).toHaveTextContent("network policies");
    expect(screen.getByText("az aks update --enable-azure-rbac").tagName).toBe("PRE");
    // the pane's own header controls are unchanged
    expect(screen.getByRole("button", { name: "New question" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "History" })).toBeInTheDocument();
  });

  it("keeps earlier questions below and lets a newer practice question take over", () => {
    let cards = applyLive(applyLive([], q(1, 100)), ans(1));
    cards = applyLive(cards, q(2, 200));
    renderPane(cards);
    expect(screen.getByText("Earlier questions")).toBeInTheDocument();
    expect(screen.getByText("Question 2?")).toBeInTheDocument();

    const practiceQ = { type: "question" as const, id: "tf-01", topic: "terraform", topic_name: "Terraform & IaC", level: "mid" as const, text: "How do you manage Terraform state in a team?" };
    renderPane(cards, { question: practiceQ, questionAt: 300 });
    expect(screen.getByText(practiceQ.text)).toBeInTheDocument();
  });

  it("shows practice as before when nothing was detected", () => {
    renderPane([]);
    expect(screen.getByText(/Pick a topic and press New question/)).toBeInTheDocument();
  });
});

describe("screen solver cards", () => {
  it("keeps the screen source and labels the card", () => {
    const msg = parseServerMessage(
      '{"type":"live_question","id":7,"text":"Two Sum","at":100,"source":"screen","manual":true}',
    );
    expect(msg).toEqual({ type: "live_question", id: 7, text: "Two Sum", at: 100, source: "screen" });
    const cards = applyLive([], msg!);
    expect(cards[0].source).toBe("screen");
    renderPane(cards);
    expect(screen.getByText(/From screen/)).toBeInTheDocument();
    expect(screen.queryByText(/Interviewer asked/)).toBeNull();
  });

  it("meeting questions keep their label", () => {
    renderPane(applyLive([], q(1)));
    expect(screen.getByText(/Interviewer asked/)).toBeInTheDocument();
  });
});
