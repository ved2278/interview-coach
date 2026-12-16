import type { ReactNode } from "react";

/**
 * A small, safe Markdown renderer for AI answers: paragraphs, bullet and numbered lists,
 * fenced code blocks, **bold**, *italic* and `code`. It builds React elements only (never
 * HTML strings), so nothing in an answer can inject markup. A code fence that is still
 * streaming (no closing ```) renders as code straight away.
 */

export type Block =
  | { kind: "p"; text: string }
  | { kind: "ul"; items: string[] }
  | { kind: "ol"; items: string[]; start: number }
  | { kind: "code"; lang: string; text: string };

const BULLET = /^\s*[-*•]\s+(.*)$/;
const NUMBERED = /^\s*(\d+)[.)]\s+(.*)$/;
const FENCE = /^\s*```\s*([\w+#.-]*)\s*$/;

export function parseBlocks(src: string): Block[] {
  const lines = src.replace(/\r\n?/g, "\n").split("\n");
  const blocks: Block[] = [];
  let para: string[] = [];
  const flush = () => {
    if (para.length) blocks.push({ kind: "p", text: para.join(" ") });
    para = [];
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const fence = FENCE.exec(line);
    if (fence) {
      flush();
      const body: string[] = [];
      i++;
      while (i < lines.length && !FENCE.test(lines[i])) body.push(lines[i++]);
      blocks.push({ kind: "code", lang: fence[1] ?? "", text: body.join("\n") });
      continue;
    }
    const bullet = BULLET.exec(line);
    const numbered = NUMBERED.exec(line);
    if (bullet) {
      flush();
      const last = blocks[blocks.length - 1];
      if (last?.kind === "ul") last.items.push(bullet[1]);
      else blocks.push({ kind: "ul", items: [bullet[1]] });
    } else if (numbered) {
      flush();
      const last = blocks[blocks.length - 1];
      if (last?.kind === "ol") last.items.push(numbered[2]);
      else blocks.push({ kind: "ol", items: [numbered[2]], start: Number(numbered[1]) });
    } else if (!line.trim()) {
      flush();
    } else {
      const last = blocks[blocks.length - 1];
      // A wrapped continuation of the previous list item.
      if (!para.length && (last?.kind === "ul" || last?.kind === "ol") && /^\s{2,}\S/.test(line)) {
        last.items[last.items.length - 1] += " " + line.trim();
      } else {
        para.push(line.trim().replace(/^#{1,6}\s+/, ""));
      }
    }
  }
  flush();
  return blocks;
}

const INLINE = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*)/g;

export function inline(text: string): ReactNode[] {
  return text.split(INLINE).map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4)
      return <strong key={i}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2)
      return (
        <code key={i} className="rounded bg-neutral-200/70 px-1 font-mono text-[0.85em] dark:bg-neutral-700/70">
          {part.slice(1, -1)}
        </code>
      );
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) return <em key={i}>{part.slice(1, -1)}</em>;
    return part;
  });
}

export function Markdown({ text, cursor = false }: { text: string; cursor?: boolean }) {
  const blocks = parseBlocks(text);
  const caret = cursor ? <span aria-hidden="true" className="ml-0.5 inline-block h-3.5 w-1.5 animate-pulse bg-current align-[-2px]" /> : null;
  if (!blocks.length) return <p>{caret}</p>;
  return (
    <div className="space-y-2">
      {blocks.map((b, i) => {
        const tail = i === blocks.length - 1 ? caret : null;
        switch (b.kind) {
          case "p":
            return (
              <p key={i} className="whitespace-pre-wrap">
                {inline(b.text)}
                {tail}
              </p>
            );
          case "ul":
            return (
              <ul key={i} className="list-disc space-y-0.5 pl-5">
                {b.items.map((it, j) => (
                  <li key={j}>
                    {inline(it)}
                    {j === b.items.length - 1 ? tail : null}
                  </li>
                ))}
              </ul>
            );
          case "ol":
            return (
              <ol key={i} start={b.start} className="list-decimal space-y-0.5 pl-5">
                {b.items.map((it, j) => (
                  <li key={j}>
                    {inline(it)}
                    {j === b.items.length - 1 ? tail : null}
                  </li>
                ))}
              </ol>
            );
          case "code":
            return (
              <pre
                key={i}
                aria-label={b.lang ? `${b.lang} code` : "code"}
                className="overflow-x-auto rounded bg-neutral-900 p-2 font-mono text-xs text-neutral-100 dark:bg-black"
              >
                {b.text}
                {tail}
              </pre>
            );
        }
      })}
    </div>
  );
}
