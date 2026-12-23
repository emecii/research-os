"use strict";

// Only explicitly chosen text reaches the session API. Never upload a log or file path.
function readSessionLog(raw) {
  const events = [], responses = [], claude = [];
  let sessionId;
  const add = (list, role, value) => {
    if (typeof value !== "string" || !value.trim()) return;
    if (/^\s*<(?:environment_context|permissions instructions|local-command-|command-name|system-reminder|user_instructions|app-context|turn_aborted|collaboration_mode|subagent_notification)/i.test(value)
        || /^# AGENTS\.md instructions for /i.test(value)) return;
    list.push({ role, text: value });
  };
  for (const line of raw.split("\n")) {
    if (!line.trim()) continue;
    let r;
    try { r = JSON.parse(line); } catch { throw Error("Invalid JSONL. Choose a single session file."); }
    if (!r || typeof r !== "object" || Array.isArray(r)) continue;
    const p = r.payload;
    if (r.isSidechain || r.isMeta) continue;
    const id = r.type === "session_meta" ? p?.id : r.sessionId;
    if (id && sessionId && id !== sessionId) throw Error("This file contains multiple sessions.");
    if (id) sessionId = id;
    if (r.type === "event_msg" && ["user_message", "agent_message"].includes(p?.type)) {
      if (p.phase !== "commentary")
        add(events, p.type === "user_message" ? "user" : "assistant", p.message);
      continue;
    }
    const codex = r.type === "response_item" && p?.type === "message";
    const message = codex ? p : r.message;
    const role = message?.role;
    if (!["user", "assistant"].includes(role) || (!codex && r.type !== role)
        || message.phase === "commentary") continue;
    const content = message.content;
    const kinds = codex ? [role === "user" ? "input_text" : "output_text"] : ["text"];
    if (Array.isArray(content)) {
      const blocks = content.filter(b => kinds.includes(b?.type) && typeof b.text === "string");
      add(codex ? responses : claude, role, blocks.map(b => b.text).join("\n"));
    } else if (!codex) add(claude, role, content);
  }
  if (claude.length && (responses.length || events.length)) throw Error("Choose one provider's session at a time.");
  // Codex can log the same turn twice. Prefer the user-facing stream.
  const completeEvents = events.length && ["user", "assistant"].every(role =>
    events.some(m => m.role === role) || !responses.some(m => m.role === role));
  const messages = claude.length ? claude : completeEvents ? events : responses;
  if (!messages.length) throw Error("No conversation found. Choose a Codex rollout or Claude Code session JSONL file.");
  const skipped = Math.max(0, messages.length - 80);
  return { provider: claude.length ? "claude" : "codex", messages: messages.slice(-80), skipped };
}

function chooseSessionLog(dialog, next) {
  const { d, body, action, error } = dialog("Import session");
  const file = el("input");
  file.type = "file";
  file.accept = ".jsonl";
  file.setAttribute("aria-label", "Choose session JSONL");
  const picker = el("label", "Choose or drop a session file");
  picker.append(file);
  const help = el("details");
  help.append(el("summary", "Where are my session files?"),
    el("p", "On Mac, press ⌘⇧G in the file chooser and paste a folder below. Choose a dated rollout or a conversation file in your project folder."),
    el("code", "Codex · ~/.codex/sessions/"), el("br"),
    el("code", "Claude Code · ~/.claude/projects/"));
  const preview = group("rs-import-list"), summary = el("strong"), count = el("small");
  body.append(el("p", "Bring selected messages into a new session. Your original chat stays unchanged. Files, tools and provider login state stay behind."),
    picker, help, summary, el("small", "Previewed on this device. Select and edit the text you want to save to your lab account. Remove secrets, private details and instructions you don’t trust."), count, preview);
  let rows = [], provider, generation = 0;
  const selected = () => rows.filter(r => r.check.checked).map(r => ({role:r.role, text:r.input.value}));
  function update() {
    const items = selected();
    count.textContent = items.length + " selected · " + items.reduce((n,m) => n + m.text.length, 0).toLocaleString() + " characters";
  }
  picker.ondragover = e => e.preventDefault();
  picker.ondrop = e => {
    e.preventDefault();
    if (e.dataTransfer.files.length === 1) load(e.dataTransfer.files[0]);
  };
  file.onchange = () => load(file.files[0]);
  async function load(source) {
    const seq = ++generation;
    rows = [];
    preview.replaceChildren();
    summary.textContent = error.textContent = count.textContent = "";
    if (!source) return;
    try {
      if (source.size > 64 * 1024 * 1024) throw Error("Choose a JSONL file under 64 MiB.");
      const log = readSessionLog(await source.text());
      if (seq !== generation || !d.open) return;
      provider = log.provider;
      const name = provider === "codex" ? "Codex" : "Claude Code";
      summary.textContent = name + " · " + log.messages.length + " messages" +
        (log.skipped ? " · " + log.skipped + " older messages omitted" : "");
      const recent = button("Select last 6", () => {
        rows.forEach((r,i) => { r.check.checked = i >= rows.length - 6; });
        update();
      });
      preview.append(group("actions", recent, button("Clear selection", () => {
        rows.forEach(r => { r.check.checked = false; });
        update();
      })));
      for (const [i,m] of log.messages.entries()) {
        const check = el("input"), input = el("textarea");
        check.type = "checkbox";
        input.rows = 3;
        input.value = m.text;
        input.spellcheck = false;
        input.setAttribute("aria-label", "Message " + (i + 1));
        const label = el("label", null, "rs-check");
        label.append(check, el("span", (i + 1) + " · " + (m.role === "user" ? "You" : name)));
        input.oninput = check.onchange = update;
        rows.push({check, input, role:m.role});
        preview.append(group("rs-body", label, input));
      }
      update();
    } catch (e) { if (seq === generation) error.textContent = e.message; }
  };
  action("Continue to setup", () => {
    const messages = selected();
    if (!messages.length) throw Error("Select at least one message to continue.");
    if (messages.some(m => !m.text.trim() || m.text.length > 64000) ||
        messages.reduce((n,m) => n + m.text.length, 0) > 120000)
      throw Error("Select up to 120,000 characters total, with 1–64,000 per message.");
    return () => next({provider, messages});
  });
  d.showModal();
}
