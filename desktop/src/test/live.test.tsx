import { render, screen } from "@testing-library/react";
import { PracticePane } from "../components/PracticePane";
import type { PracticeView } from "../hooks/useBackend";
import {
  applyLive,
  MAX_LIVE_CARDS,
  parseServerMessage,
  parseSolution,
  type LiveAnswerMessage,
  type LiveCard,
} from "../lib/protocol";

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

describe("Analyze Screen", () => {
  const solution = {
    problem: "Return indices of the two numbers that add up to target.",
    language: "Python",
    extracted_code: "class Solution:\n    def twoSum(self, nums, target):\n        pass",
    code: "class Solution:\n    def twoSum(self, nums, target):\n        seen = {}",
    steps: ["Walk the array once", "Look up the complement"],
    time_complexity: "O(n)",
    space_complexity: "O(n)",
    examples: [{ input: "nums=[2,7,11,15], target=9", output: "[0,1]", explanation: "" }],
    edge_cases: ["duplicates like [3,3]"],
  };

  function pane(props: Partial<Parameters<typeof PracticePane>[0]> = {}) {
    return render(
      <PracticePane
        practice={practice}
        live={[]}
        connected
        mode="short"
        spokenAnswer=""
        onNext={() => {}}
        onScore={() => {}}
        onLoadHistory={() => {}}
        onDeleteHistory={() => {}}
        {...props}
      />,
    );
  }

  it("is one extra button beside History that triggers the analysis", () => {
    const onAnalyze = vi.fn();
    pane({ onAnalyzeScreen: onAnalyze });
    const buttons = screen.getAllByRole("button").map((b) => b.textContent);
    expect(buttons).toEqual(["New question", "History", "Analyze Screen"]);
    screen.getByRole("button", { name: "Analyze Screen" }).click();
    expect(onAnalyze).toHaveBeenCalledTimes(1);
  });

  it("is disabled while analyzing or offline", () => {
    const { unmount } = pane({ onAnalyzeScreen: () => {}, analyzing: true });
    expect(screen.getByRole("button", { name: "Analyze Screen" })).toBeDisabled();
    unmount();
    pane({ onAnalyzeScreen: () => {}, connected: false });
    expect(screen.getByRole("button", { name: "Analyze Screen" })).toBeDisabled();
  });

  it("parses the structured solution and ignores junk", () => {
    expect(parseSolution(solution)).toEqual(solution);
    expect(parseSolution({ language: "Python" })).toBeUndefined();
    expect(parseSolution("nope")).toBeUndefined();
    const msg = parseServerMessage(
      JSON.stringify({ ...ans(3), solution: { ...solution, examples: [{ input: 1 }, "x"], steps: [2] } }),
    );
    expect(msg && msg.type === "live_answer" && msg.solution?.examples).toEqual([]);
    expect(parseServerMessage('{"type":"screen_started","kind":"window"}')).toEqual({ type: "screen_started", kind: "window" });
    expect(parseServerMessage('{"type":"screen_done"}')).toEqual({ type: "screen_done" });
  });

  it("shows question, language, approach, code, complexity, examples, edge cases", () => {
    let cards = applyLive([], { type: "live_question", id: 9, text: "1. Two Sum", at: 100, source: "screen" });
    cards = applyLive(cards, { ...ans(9), question: "Two Sum", answer: "One pass with a hash map.", solution });
    pane({ live: cards });
    expect(screen.getByText(/From screen/)).toBeInTheDocument();
    expect(screen.getByText("Two Sum")).toBeInTheDocument();
    expect(screen.getByLabelText("Language and complexity")).toHaveTextContent("Python · Time O(n) · Space O(n)");
    expect(screen.getByRole("list", { name: "Approach" })).toHaveTextContent("Look up the complement");
    expect(screen.getByLabelText("Solution code")).toHaveTextContent("seen = {}");
    expect(screen.getByRole("list", { name: "Examples" })).toHaveTextContent("[0,1]");
    expect(screen.getByRole("list", { name: "Edge cases" })).toHaveTextContent("duplicates like [3,3]");
    expect(screen.getByText("One pass with a hash map.")).toBeInTheDocument();
    expect(screen.getByText("Code found on screen")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Key points" })).toBeNull();
  });
});
