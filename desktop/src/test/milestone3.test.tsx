import { fireEvent, render, screen } from "@testing-library/react";
import { setupHint } from "../App";
import { PracticePane, scoreColour } from "../components/PracticePane";
import type { PracticeView } from "../hooks/useBackend";
import { answerFromTranscript, parseServerMessage, splitCode, type ScoreMessage } from "../lib/protocol";

const question = {
  type: "question" as const,
  id: "k8s-01",
  topic: "kubernetes",
  topic_name: "Kubernetes & AKS",
  level: "mid" as const,
  text: "A pod is stuck in CrashLoopBackOff. How do you troubleshoot it?",
};

const score: ScoreMessage = {
  type: "score",
  request_id: "r1",
  attempt_id: 3,
  question_id: "k8s-01",
  question: question.text,
  mode: "coding",
  engine: "mistral",
  score: 7,
  covered: ["describe pod"],
  missed: ["OOMKilled"],
  feedback: "Good start.",
  model_answer: "First check events:\n```bash\nkubectl describe pod web-1\n```\nThen logs.",
};

const base: PracticeView = {
  topics: [{ id: "kubernetes", name: "Kubernetes & AKS", count: 8 }],
  question: null,
  questionAt: 0,
  scoringId: null,
  score: null,
  scoreError: null,
  history: null,
};

function renderPane(practice: Partial<PracticeView> = {}, spokenAnswer = "") {
  const props = {
    practice: { ...base, ...practice },
    connected: true,
    mode: "short" as const,
    spokenAnswer,
    onNext: vi.fn(),
    onScore: vi.fn(),
    onLoadHistory: vi.fn(),
    onDeleteHistory: vi.fn(),
  };
  const view = render(<PracticePane {...props} />);
  return { props, view };
}

describe("practice protocol helpers", () => {
  it("parses question, score and history and rejects bad frames", () => {
    expect(parseServerMessage(JSON.stringify(question))).toEqual(question);
    expect(parseServerMessage(JSON.stringify(score))).toEqual(score);
    expect(parseServerMessage(JSON.stringify({ ...score, score: 42 }))).toMatchObject({ score: 10 });
    expect(parseServerMessage(JSON.stringify({ ...score, mode: "essay" }))).toBeNull();
    expect(parseServerMessage(JSON.stringify({ ...question, level: "guru" }))).toBeNull();
    const hist = { type: "history", attempts: [{ id: 1, at: 1, topic: "k", question: "q", score: 5, mode: "short", engine: "m" }], stats: [] };
    expect(parseServerMessage(JSON.stringify(hist))).toMatchObject({ type: "history" });
  });

  it("splits model answers into prose and code", () => {
    expect(splitCode(score.model_answer)).toEqual([
      { code: false, text: "First check events:" },
      { code: true, text: "kubectl describe pod web-1" },
      { code: false, text: "Then logs." },
    ]);
    expect(splitCode("just prose")).toEqual([{ code: false, text: "just prose" }]);
  });

  it("builds the spoken answer from You lines after the question", () => {
    const line = (at: number, source: "you" | "meeting", text: string) => ({
      type: "transcript" as const, source, text, engine: "deepgram", at, duration: 1,
    });
    const lines = [line(90, "you", "old"), line(101, "meeting", "q"), line(102, "you", "I check"), line(105, "you", "the logs")];
    expect(answerFromTranscript(lines, 101)).toBe("I check the logs");
  });

  it("explains which keys are missing", () => {
    const none = { deepgram: false, groq: false, mistral: false, anthropic: false };
    expect(setupHint(none)).toMatch(/Deepgram and Mistral/);
    expect(setupHint({ ...none, deepgram: true })).toMatch(/AI answers/);
    expect(setupHint({ ...none, mistral: true })).toMatch(/speech/);
    expect(setupHint({ ...none, groq: true })).toBeNull();
    expect(scoreColour(9)).toContain("emerald");
    expect(scoreColour(2)).toContain("red");
  });
});

describe("PracticePane", () => {
  it("asks for a question with the chosen topic and level", () => {
    const { props } = renderPane();
    fireEvent.change(screen.getByLabelText("Topic"), { target: { value: "kubernetes" } });
    fireEvent.change(screen.getByLabelText("Level"), { target: { value: "senior" } });
    fireEvent.click(screen.getByRole("button", { name: "New question" }));
    expect(props.onNext).toHaveBeenCalledWith("kubernetes", "senior");
  });

  it("fills the answer from speech, allows edits, and scores", () => {
    const { props, view } = renderPane({ question, questionAt: 100 }, "I run kubectl describe");
    const box = screen.getByLabelText("Your answer") as HTMLTextAreaElement;
    expect(box.value).toBe("I run kubectl describe");
    view.rerender(<PracticePane {...props} spokenAnswer="I run kubectl describe and logs" />);
    expect(box.value).toBe("I run kubectl describe and logs");
    fireEvent.change(box, { target: { value: "my own words" } });
    view.rerender(<PracticePane {...props} spokenAnswer="newer speech" />);
    expect(box.value).toBe("my own words");
    fireEvent.click(screen.getByRole("button", { name: "Score answer" }));
    expect(props.onScore).toHaveBeenCalledWith("my own words");
    fireEvent.click(screen.getByRole("button", { name: "Use transcript" }));
    expect(box.value).toBe("newer speech");
  });

  it("shows scoring progress, errors and the score card", () => {
    const { props, view } = renderPane({ question, scoringId: "r1" }, "an answer");
    expect(screen.getByRole("button", { name: "Scoring…" })).toBeDisabled();
    view.rerender(<PracticePane {...props} practice={{ ...base, question, scoreError: "AI scoring unavailable" }} />);
    expect(screen.getByRole("alert")).toHaveTextContent("AI scoring unavailable");
    view.rerender(<PracticePane {...props} practice={{ ...base, question, score }} />);
    expect(screen.getByText("7/10")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Missed" })).toHaveTextContent("OOMKilled");
    expect(screen.getByText("kubectl describe pod web-1").tagName).toBe("PRE");
  });

  it("shows history with averages and confirms before deleting all", () => {
    const history = {
      type: "history" as const,
      attempts: [{ id: 5, at: 1765850000, topic: "kubernetes", question: question.text, score: 6, mode: "short" as const, engine: "mistral" }],
      stats: [{ topic: "kubernetes", count: 1, average: 6 }],
    };
    const { props } = renderPane({ history });
    fireEvent.click(screen.getByRole("button", { name: "History" }));
    expect(props.onLoadHistory).toHaveBeenCalled();
    expect(screen.getByRole("table", { name: "Average score by topic" })).toHaveTextContent("Kubernetes & AKS");
    fireEvent.click(screen.getByRole("button", { name: "Delete attempt 5" }));
    expect(props.onDeleteHistory).toHaveBeenCalledWith(5);
    fireEvent.click(screen.getByRole("button", { name: "Delete all history…" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete all" }));
    expect(props.onDeleteHistory).toHaveBeenLastCalledWith();
  });
});
