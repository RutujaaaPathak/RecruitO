/** Only pages of the candidate's own dashboard become links. */
export const LINK = /^\[([^\]]+)\]\((\/dashboard\/[\w\-/?=&]*)\)$/;

/** The same answer as plain text, for the clipboard. */
export const plain = (content: string) => content.split("\n").filter(l => !LINK.test(l.trim()) && !l.trim().startsWith("```")).join("\n")
  .replace(/\*\*([^*]+)\*\*/g, "$1").replace(/^#{1,6}\s+/gm, "").trim();
