import { Fragment, type ReactNode } from "react";
import { ButtonLink } from "../../../components/system";
import { LINK } from "./plain";

/* Shows an answer with its headings, lists and code. The text only ever becomes React text, never HTML. */

type Item = { text: string; level: number; mark: string | null };
type Block =
  | { kind: "text" | "title"; text: string }
  | { kind: "list"; items: Item[] }
  | { kind: "code"; text: string }
  | { kind: "links"; links: { label: string; to: string }[] };

/** Lines that the answers use as titles of their parts. */
const TITLES = new Set(["From your resume", "From your roadmap", "General tip"]);
const ITEM = /^(\s*)(?:[-*•]|(\d{1,2})[.)])\s+(.*)$/;

function parse(content: string): Block[] {
  const blocks: Block[] = [];
  let code: string[] | null = null, gap = true;
  for (const line of content.replace(/\r/g, "").split("\n")) {
    if (line.trim().startsWith("```")) {
      if (code) blocks.push({ kind: "code", text: code.join("\n") });
      code = code ? null : [];
      gap = true;
      continue;
    }
    if (code) { code.push(line); continue; }
    const text = line.trim(), last = blocks[blocks.length - 1];
    if (!text || /^([-*_])\1{2,}$/.test(text)) { gap = true; continue; }
    const link = LINK.exec(text), item = ITEM.exec(line), title = /^#{1,6}\s+(.*)$/.exec(text)?.[1] ?? (TITLES.has(text) ? text : null);
    if (link) {
      const found = { label: link[1], to: link[2] };
      if (last?.kind === "links") last.links.push(found); else blocks.push({ kind: "links", links: [found] });
    } else if (title) blocks.push({ kind: "title", text: title.replace(/\*\*/g, "") });
    else if (item) {
      const entry = { text: item[3], mark: item[2] ? item[2] + "." : null, level: item[1].length > 1 ? 1 : 0 };
      if (last?.kind === "list" && !(gap && entry.mark && !last.items.some(i => i.mark))) {
        // Bullets below a numbered step belong to that step.
        if (!entry.mark && last.items.some(i => i.mark)) entry.level = 1;
        last.items.push(entry);
      } else blocks.push({ kind: "list", items: [entry] });
    } else if (last?.kind === "list" && /^\s{2,}/.test(line)) last.items.push({ text, mark: "", level: last.items[last.items.length - 1].level });
    else if (last?.kind === "text" && !gap) last.text += "\n" + text;
    else blocks.push({ kind: "text", text });
    gap = false;
  }
  if (code?.length) blocks.push({ kind: "code", text: code.join("\n") });
  return blocks;
}

function Words({ text }: { text: string }): ReactNode {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`|(?<![\w*])\*[^*\s][^*]*\*(?![\w*]))/g).map((part, i) =>
    /^\*\*.+\*\*$/.test(part) ? <strong key={i} className="font-semibold">{part.slice(2, -2)}</strong>
      : /^`.+`$/.test(part) ? <code key={i} className="rounded bg-sunken px-1 py-0.5 font-mono text-[0.92em]">{part.slice(1, -1)}</code>
      : /^\*.+\*$/.test(part) ? <em key={i}>{part.slice(1, -1)}</em>
      : <Fragment key={i}>{part}</Fragment>);
}

export default function ChatText({ content }: { content: string }) {
  return <div className="space-y-3 text-[15px] leading-relaxed [overflow-wrap:anywhere]">{parse(content).map((block, i) => {
    if (block.kind === "title") return <h3 key={i} className="pt-1 text-[15px] font-semibold tracking-normal">{block.text}</h3>;
    if (block.kind === "code") return <pre key={i} tabIndex={0} aria-label="Code example" className="rc-focus overflow-x-auto rounded-lg border border-line bg-sunken p-3 font-mono text-[13px] leading-normal"><code>{block.text}</code></pre>;
    if (block.kind === "links") return <div key={i} className="flex flex-wrap gap-2 pt-1">{block.links.map(l => <ButtonLink key={l.to} to={l.to}>{l.label}</ButtonLink>)}</div>;
    if (block.kind === "list") return <ul key={i} role="list" className="space-y-1.5">{block.items.map((item, n) =>
      <li key={n} className={"flex gap-2.5" + (item.level ? " pl-6" : "")}>
        <span aria-hidden={!item.mark} className={"shrink-0 text-faint tabular-nums" + (item.mark ? " min-w-5" : " w-2")}>{item.mark ?? "•"}</span>
        <span className="min-w-0"><Words text={item.text} /></span>
      </li>)}</ul>;
    return <p key={i} className="whitespace-pre-line"><Words text={block.text} /></p>;
  })}</div>;
}
