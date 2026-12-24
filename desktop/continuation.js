"use strict";
// Extractive and offline. Never treat tool results, model reasoning, system
// messages or opaque compaction payloads as user-visible summaries.
function continuationBrief(log) {
  const clean = value => value
    .replace(/-----BEGIN [^\n]*PRIVATE KEY-----[\s\S]*?(?:-----END [^\n]*PRIVATE KEY-----|$)/g,"[private key omitted]")
    .replace(/\b(?:ros_(?:agent_|web_|view_)?|sk-|gh[pousr]_|github_pat_|AIza|xox[baprs]-)[a-zA-Z0-9_-]{12,}/g,"[credential omitted]")
    .replace(/\b(bearer|password|api[_ -]?key|access[_ -]?token|secret)\s*[:=]?\s+[^\s,;]+/gi,"$1 [redacted]")
    .replace(/\b(password|api[_-]?key|access[_-]?token|secret)\s*[:=]\s*[^\s,;]+/gi,"$1=[redacted]")
    .replace(/\/(?:Users|Volumes|home|private\/var|var\/folders)\/[^\s)\]}>"`]+/g,"[local path]")
    .replace(/\r\n/g,"\n").trim();
  function excerpt(value, limit) {
    const text = clean(value);
    if (text.length <= limit) return text;
    // Keep both the conclusion and the limitations/next step at the end.
    const split = Math.floor(limit * 0.63);
    const head = text.slice(0,split), tail = text.slice(-(limit-split));
    const end = head.lastIndexOf("\n"), begin = tail.indexOf("\n");
    return (end > split*.65 ? head.slice(0,end) : head).trimEnd() +
      "\n\n[… excerpt …]\n\n" + (begin >= 0 && begin < tail.length*.35 ? tail.slice(begin) : tail).trimStart();
  }
  const turns = log.messages;
  const summary = typeof log.summary === "string" && log.summary.trim().length >= 24
    ? excerpt(log.summary,1800) : "";
  const sections = [];
  function add(name, value) {
    if (value && !sections.some(section=>section.text === value)) sections.push({name,text:value});
  }
  if (summary) add("Session summary",summary);
  const recent = turns.slice(-16);
  let answer = recent.findLastIndex(m=>m.role==="assistant" && m.text.trim().length >= 80);
  if (answer < 0) answer = recent.findLastIndex(m=>m.role==="assistant");
  const question = recent.slice(0,answer < 0 ? recent.length : answer).filter(m=>m.role==="user");
  const focus = question.findLast(m=>m.text.trim().length >= 32) || question.at(-1);
  if (focus) add("Research question",excerpt(focus.text,480));
  if (answer >= 0) add("Last substantive reply",excerpt(recent[answer].text,summary ? 1100 : 2200));
  const tail = answer < 0 ? recent : recent.slice(answer+1);
  const latest = tail.findLast(m=>m.role==="user");
  if (latest) add("Latest request",excerpt(latest.text,420));
  if (answer >= 0 && tail.at(-1)?.role==="assistant")
    add("Latest reply",excerpt(tail.at(-1).text,200));
  if (!sections.length) throw Error("No readable context. Choose messages to continue.");
  return {kind:summary ? "summary" : "excerpts", count:turns.length,
    text:sections.map(s=>"## " + s.name + "\n\n" + s.text).join("\n\n")};
}
