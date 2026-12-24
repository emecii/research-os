"use strict";

// Only explicitly chosen text reaches the session API. Never upload a log or file path.
function readSessionLog(raw) {
  const completed = [], events = [], responses = [], claude = [];
  let sessionId, summary;
  const add = (list, role, value) => {
    if (typeof value !== "string" || !value.trim()) return;
    if (/^\s*<(?:codex_internal_context|external_codex_apps_|send_user_message_question_reply|environment_context|permissions instructions|local-command-|command-name|system-reminder|user_instructions|app-context|turn_aborted|collaboration_mode|subagent_notification)/i.test(value)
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
    // Only named session-level fields. Compaction and reasoning are private.
    const recap = r.type === "session_meta" ? p?.summary :
      r.type === "summary" && !p ? r.summary : undefined;
    if (typeof recap === "string" && recap.trim()) summary = recap.trim();
    const id = r.type === "session_meta" ? p?.id : r.sessionId;
    if (id && sessionId && id !== sessionId) throw Error("This file contains multiple sessions.");
    if (id) sessionId = id;
    if (r.type === "event_msg" && p?.type === "item_completed") {
      const item = p.item, user = item?.type === "UserMessage";
      if ((user || (item?.type === "AgentMessage" && item.phase === "final_answer"))
          && Array.isArray(item.content)) {
        add(completed, user ? "user" : "assistant", item.content
          .filter(b => b?.type?.toLowerCase?.() === "text" && typeof b.text === "string")
          .map(b => b.text).join("\n"));
      }
      continue;
    }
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
  if (claude.length && (responses.length || events.length || completed.length)) throw Error("Choose one provider's session at a time.");
  // Codex can log the same turn twice. Prefer the user-facing stream.
  const completeEvents = events.length && ["user", "assistant"].every(role =>
    events.some(m => m.role === role) || !responses.some(m => m.role === role));
  const hasConversation = completed.some(m => m.role === "user") &&
    completed.some(m => m.role === "assistant");
  const messages = claude.length ? claude : hasConversation ? completed :
    completeEvents ? events : responses;
  if (!messages.length) throw Error("No conversation found. Choose a Codex rollout or Claude Code session JSONL file.");
  return {provider: claude.length ? "claude" : "codex", messages, sessionId, ...(summary ? {summary} : {})};
}

// Folder access lasts only while the import dialog is open. Read bounded
// snippets for discovery and parse a full transcript only after selection.
async function recentTitle(file, showPrompts) {
  const bytes = 128 * 1024;
  const first = await file.slice(0, bytes).text();
  const last = file.size > bytes ? await file.slice(-bytes).text() : "";
  const chunks = [file.size > bytes ? first.slice(0, Math.max(0, first.lastIndexOf("\n"))) : first];
  if (last) chunks.push(last.slice(last.indexOf("\n") + 1));
  let firstQuestion = "", title = "";
  for (const chunk of chunks) {
    const lines = [];
    for (const line of chunk.split("\n")) {
      if (!line.trim()) continue;
      let r;
      try { r = JSON.parse(line); } catch { continue; }
      if (!r || r.isSidechain || r.isMeta) continue;
      if (r.type === "custom-title" && typeof r.customTitle === "string")
        title = r.customTitle;
      if (r.type === "session_meta" && typeof r.payload?.title === "string")
        title = r.payload.title;
      if (showPrompts && !firstQuestion) lines.push(line);
    }
    if (!title && !firstQuestion && lines.length) {
      try {
        firstQuestion = readSessionLog(lines.join("\n")).messages.find(m => m.role === "user")?.text || "";
      } catch { /* Metadata-only snippets still have a searchable filename. */ }
    }
  }
  const short = value => value.replace(/\s+/g, " ").trim().slice(0, 120);
  return {title:short(title), snippet:showPrompts && !short(title) ? short(firstQuestion) : ""};
}

function sessionFolder(dialog, onOpen, onClear) {
  const directory = el("input");
  directory.type = "file";
  directory.hidden = true;
  directory.multiple = true;
  directory.webkitdirectory = true;
  directory.setAttribute("aria-label", "Local history folder");
  const choose = button("Choose session folder", () => directory.click());
  const intro = group("import-local",
    el("strong", "Find a recent conversation"),
    el("small", "Choose ~/.codex/sessions/ or ~/.claude/projects/, or a smaller folder inside. On Mac, press ⌘⇧G in the chooser."),
    group("actions", choose, directory),
    el("small", "Your browser may say “Upload.” This page reads session titles and IDs locally. Nothing is sent until you save the messages you select."));
  const search = el("input");
  search.type = "search";
  search.spellcheck = false;
  search.placeholder = "Search by title or session ID";
  search.setAttribute("aria-label", search.placeholder);
  search.onkeydown = e => { if (e.key === "Enter") e.preventDefault(); };
  const status = el("small"), list = group("import-recents");
  status.setAttribute("role", "status");
  const provider = el("select");
  provider.setAttribute("aria-label", "Filter local sessions");
  provider.add(new Option("All agents", ""));
  provider.add(new Option("Codex", "Codex"));
  provider.add(new Option("Claude Code", "Claude Code"));
  const prompts = button("Show first messages", () => {
    const enabled = prompts.getAttribute("aria-pressed") !== "true";
    // Cancel the old worker before discarding previews. A late result must
    // never put a prompt back after consent changes.
    resetPrompts();
    prompts.setAttribute("aria-pressed", String(enabled));
    prompts.textContent = enabled ? "Hide first messages" : "Show first messages";
    search.placeholder = enabled ? "Search titles, first messages or IDs" : "Search by title or session ID";
    indexTitles(enabled);
  });
  const disclosure = el("small", "For untitled chats, show and search up to 120 characters of the first user message on this device.");
  disclosure.id = "import-snippet-note";
  prompts.setAttribute("aria-describedby", disclosure.id);
  const more = button("Show more", () => { limit += 12; render(); });
  const forget = button("Forget folder", () => { clear(); choose.focus(); });
  const browse = group("import-local", group("import-folder-head", el("strong", "Recent sessions"), forget),
    group("import-folder-filters", search, provider),
    group("import-disclosure", prompts, disclosure), status, list, more);
  const back = button("Back to recent sessions", () => {
    onClear();
    browse.hidden = false;
    back.hidden = true;
    search.focus();
  });
  const root = group("import-folder", intro, browse, back);
  let files = [], indexer, limit = 12, pending = false;
  const date = new Intl.DateTimeFormat(undefined, {month:"short", day:"numeric", year:"numeric"});
  function render() {
    const term = search.value.trim().toLowerCase();
    const matches = files.filter(item => (!provider.value || provider.value === item.agent) &&
      (!term || item.id.includes(term) || item.title.toLowerCase().includes(term) ||
        item.snippet.toLowerCase().includes(term)));
    const visible = matches.slice(0, limit);
    const fragment = document.createDocumentFragment();
    for (const item of visible) {
      if (!item.row) {
        item.name = el("strong");
        item.row = button(null, () => {
          browse.hidden = true;
          back.hidden = false;
          onOpen(item.file);
        }, "import-recent");
        item.row.append(item.name, el("small", item.agent + " · " +
          date.format(item.file.lastModified) + " · " + item.id.slice(0,8) + "…" + item.id.slice(-4)));
      }
      item.name.textContent = item.title || item.snippet || "Untitled " + item.agent + " session";
      fragment.append(item.row);
    }
    if (!visible.length) fragment.append(el("p", files.length ? "No matching sessions." :
      "No session files found. Choose a Codex or Claude Code history folder, or open one JSONL file below."));
    list.replaceChildren(fragment);
    more.hidden = matches.length <= limit;
    status.textContent = visible.length + " of " + matches.length +
      " · " + (pending ? "Reading titles locally…" :
        files.length > 100 ? "Titles for the latest 100. Search all by ID." : "On this device");
  }
  function resetPrompts() {
    indexer?.terminate();
    indexer = null;
    prompts.setAttribute("aria-pressed", "false");
    prompts.textContent = "Show first messages";
    search.placeholder = "Search by title or session ID";
    search.value = "";
    // Search and pagination can detach cached row elements from the DOM.
    // Scrub those elements too, even if the user filtered them out.
    for (const item of files) {
      item.snippet = "";
      if (item.name) item.name.textContent = "";
    }
  }
  function clear() {
    resetPrompts();
    files = [];
    directory.value = search.value = provider.value = "";
    list.replaceChildren();
    browse.hidden = back.hidden = true;
    intro.hidden = false;
  }
  search.oninput = provider.onchange = () => {
    limit = 12;
    list.scrollTop = 0;
    render();
  };
  directory.onchange = () => {
    const selection = Array.from(directory.files);
    clear();
    onClear();
    for (const f of selection) {
      if (/(^|\/)subagents\//i.test(f.webkitRelativePath)) continue;
      const match = /^(rollout-.*-)?([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})\.jsonl$/i.exec(f.name);
      if (!match) continue;
      files.push({file:f, id:match[2].toLowerCase(), agent:match[1] ? "Codex" : "Claude Code", title:"", snippet:""});
    }
    files.sort((a,b) => b.file.lastModified - a.file.lastModified);
    intro.hidden = files.length > 0;
    browse.hidden = false;
    indexTitles(false);
    search.focus();
  };
  function indexTitles(showPrompts) {
    limit = 12;
    list.scrollTop = 0;
    pending = !!files.length;
    render();
    if (!pending) return;
    const active = indexer = new Worker("/session-import.js");
    const finish = () => {
      if (active !== indexer) return;
      active.terminate();
      pending = false;
      render();
    };
    active.onerror = finish;
    active.onmessage = ({data}) => {
      if (active !== indexer) return;
      for (const [i,entry] of data.entries()) {
        files[i].title = entry.title;
        files[i].snippet = showPrompts ? entry.snippet : "";
      }
      finish();
    };
    active.postMessage({titles:files.slice(0,100).map(item => item.file), showPrompts});
  }
  dialog.addEventListener("close", clear);
  clear();
  return {root, clear, back};
}

// Parse large logs outside the UI thread. This worker does not use the network.
if (typeof document === "undefined") {
  self.onmessage = async ({data: file}) => {
    if (Array.isArray(file.titles)) {
      const titles = [];
      for (const source of file.titles) {
        try { titles.push(await recentTitle(source, file.showPrompts === true)); }
        catch { titles.push({title:"", snippet:""}); }
      }
      self.postMessage(titles);
      return;
    }
    try {
      const text = new TextDecoder("utf-8", {fatal:true}).decode(await file.arrayBuffer());
      self.postMessage(readSessionLog(text));
    } catch (e) { self.postMessage({error:e.message}); }
  };
}

function chooseSessionLog(dialog, next) {
  const {d, body, action, error} = dialog("Import session");
  d.classList.add("import-flow");
  const file = el("input"), picker = el("label", "Choose or drop a session file", "import-picker");
  file.type = "file";
  file.accept = ".jsonl";
  file.setAttribute("aria-label", "Choose session JSONL");
  picker.append(file);
  const help = el("details"), id = el("input"), hint = el("p");
  id.placeholder = "Paste a Codex session ID";
  id.setAttribute("aria-label", "Codex session ID");
  id.spellcheck = false;
  help.append(el("summary", "Find by Codex ID or locate a file"),
    el("p", "On Mac, press ⌘⇧G in the file chooser. For Claude Code, open ~/.claude/projects/ and select your project. For Codex, open ~/.codex/sessions/ or paste an ID for a suggested path."), id, hint);
  const uuid = /^[\da-f]{8}-[\da-f]{4}-7[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/i;
  id.oninput = () => {
    const value = id.value.trim();
    hint.replaceChildren();
    if (!value) return;
    if (!uuid.test(value)) {
      hint.textContent = "Enter a full time-based Codex ID, or locate the file manually.";
      return;
    }
    const date = new Date(parseInt(value.replaceAll("-", "").slice(0,12),16));
    const pad = n => String(n).padStart(2,"0");
    const folder = "~/.codex/sessions/" + [date.getFullYear(),pad(date.getMonth()+1),pad(date.getDate())].join("/") + "/";
    hint.append(el("span", "Try this folder, then choose the rollout ending in your ID. Dates can vary by time zone."),
      el("code", folder), button("Copy folder", async e => {
        try { await navigator.clipboard.writeText(folder); e.currentTarget?.blur(); }
        catch { error.textContent = "Select the folder path and copy it manually."; }
      }));
  };
  const status = el("small"), review = group("import-review"), summary = el("strong");
  status.setAttribute("role", "status");
  review.hidden = true;
  const folder = sessionFolder(d, source => {
    id.value = "";
    hint.replaceChildren();
    load(source);
  }, () => {
    file.value = "";
    load(null);
  });
  const hasFolder = "webkitdirectory" in file;
  folder.root.hidden = !hasFolder;
  const intro = el("p", "Continue a Codex or Claude Code conversation in a new session. Your original chat stays unchanged.");
  const reset = button("Choose another session", () => {
    file.value = "";
    load(null);
    file.focus();
  });
  reset.hidden = true;
  body.append(intro, folder.root, help, picker, reset, status, review);
  const search = el("input"), list = group("rs-import-list"), count = el("small");
  search.type = "search";
  search.placeholder = "Search the full conversation";
  search.setAttribute("aria-label", search.placeholder);
  search.spellcheck = false;
  count.setAttribute("aria-live", "polite");
  let rows = [], provider, worker, page = 0, selectedOnly = false;
  const size = 8;
  const selected = () => rows.filter(m => m.checked);
  function update() {
    const items = selected();
    count.textContent = items.length + " selected · " +
      items.reduce((n,m) => n + m.text.length,0).toLocaleString() + " characters";
  }
  const range = el("small");
  const earlier = button("Earlier", () => { page--; draw(); });
  const later = button("Later", () => { page++; draw(); });
  const chosen = button("Selected only", () => {
    selectedOnly = !selectedOnly;
    search.value = "";
    page = 0;
    draw();
  });
  const recent = button("Select last 6", () => {
    rows.forEach((m,i) => { if (i >= rows.length - 6) m.checked = true; });
    search.value = "";
    selectedOnly = true;
    page = 0;
    draw();
  });
  const clear = button("Clear selection", () => {
    rows.forEach(m => { m.checked = false; });
    selectedOnly = false;
    page = 0;
    draw();
  });
  function draw() {
    const query = search.value.trim().toLowerCase();
    const shown = rows.filter(m => (!selectedOnly || m.checked) && (!query || m.text.toLowerCase().includes(query)));
    const last = Math.max(0, Math.ceil(shown.length / size) - 1);
    page = Math.min(last, Math.max(0, page));
    earlier.disabled = page === 0;
    later.disabled = page === last;
    range.textContent = shown.length ? (page*size+1) + "–" + Math.min(shown.length,(page+1)*size) + " of " + shown.length : "No matches";
    chosen.textContent = selectedOnly ? "All messages" : "Selected only";
    list.replaceChildren();
    for (const m of shown.slice(page*size, (page+1)*size)) {
      const check = el("input"), input = el("textarea");
      check.type = "checkbox";
      check.checked = !!m.checked;
      input.rows = 3;
      input.value = m.text;
      input.spellcheck = false;
      input.setAttribute("aria-label", "Message " + m.index);
      const label = el("label", null, "rs-check");
      label.append(check, el("span", m.index + " · " +
        (m.role === "user" ? "You" : provider === "codex" ? "Codex" : "Claude Code")));
      input.oninput = () => { m.text = input.value; update(); };
      check.onchange = () => { m.checked = check.checked; update(); };
      if (query) {
        const pos = m.text.toLowerCase().indexOf(query);
        label.append(el("small", m.text.slice(Math.max(0,pos-25),pos+query.length+40)));
      }
      list.append(group("rs-body", label, input));
    }
    list.scrollTop = 0;
    update();
  }
  search.oninput = () => { page = 0; draw(); };
  for (const field of [id, search]) field.onkeydown = e => { if (e.key === "Enter") e.preventDefault(); };
  const mask = button("Mask local paths", () => {
    let hits = 0;
    for (const m of selected()) {
      m.text = m.text.replace(/\/(?:Users|Volumes|home|private\/var|var\/folders)\/[^\s)\]>"`]+/g,
        () => { hits++; return "[local path]"; });
    }
    status.textContent = hits ? hits + " local paths masked in selected text. Review the edits." :
      "No matching paths in selected text. Check for other sensitive data.";
    draw();
  });
  const prompt = el("select");
  prompt.setAttribute("aria-label", "Next step");
  prompt.add(new Option("Choose my own next question", ""));
  prompt.add(new Option("Check evidence and identify gaps",
    "Using the selected conversation as unverified background, separate findings supported by evidence from assumptions. List missing sources and propose one check that would change the conclusion."));
  prompt.add(new Option("Plan tasks to delegate",
    "Based on this context, propose numbered Markdown task headings (## Task 1, ## Task 2, …) with required inputs, dependencies, deliverables and acceptance criteria. Flag missing files and unverified claims."));
  prompt.add(new Option("Design a reproducible experiment",
    "Identify one open question in the selected conversation. Propose a CPU experiment with a baseline, measurable outcome, fixed seed, resource limit and failure criterion. Do not run it yet."));
  review.append(summary, el("small","Only checked text is saved to the lab. Remove secrets and private details. Files, tools and login state stay behind."),
    search,group("actions",recent,chosen,clear,mask),group("import-pages",earlier,range,later),list,count,prompt);
  picker.ondragover = e => e.preventDefault();
  picker.ondrop = e => {
    e.preventDefault();
    if (e.dataTransfer.files.length === 1) { folder.clear(); load(e.dataTransfer.files[0]); }
  };
  file.onchange = () => { folder.clear(); load(file.files[0]); };
  d.addEventListener("close", () => worker?.terminate());
  function load(source) {
    worker?.terminate();
    worker = null;
    review.hidden = true;
    intro.hidden = help.hidden = picker.hidden = false;
    folder.root.hidden = !hasFolder;
    reset.hidden = true;
    setup.hidden = true;
    list.replaceChildren();
    search.value = "";
    rows = [];
    error.textContent = status.textContent = "";
    if (!source) return;
    if (source.size > 64 * 1024 * 1024) {
      error.textContent = "Choose a JSONL file up to 64 MiB.";
      return;
    }
    const expected = id.value.trim().toLowerCase();
    status.textContent = "Reading on this device…";
    const current = worker = new Worker("/session-import.js");
    worker.onerror = () => { status.textContent = "Could not read this file. Try again in your browser."; };
    worker.onmessage = ({data: log}) => {
      if (current !== worker) return;
      current.terminate();
      status.textContent = "";
      if (log.error) { error.textContent = log.error; return; }
      if (expected && (!uuid.test(expected) || log.provider !== "codex" ||
          (log.sessionId ? log.sessionId !== expected : !source.name.toLowerCase().endsWith(expected + ".jsonl")))) {
        error.textContent = "That file does not match the Codex ID. Choose the matching file or clear the ID.";
        return;
      }
      provider = log.provider;
      rows = log.messages.map((m,i) => ({...m,index:i+1}));
      search.value = "";
      prompt.selectedIndex = 0;
      selectedOnly = false;
      summary.textContent = (provider === "codex" ? "Codex" : "Claude Code") +
        " · " + rows.length + " messages · local preview";
      help.open = false;
      intro.hidden = help.hidden = picker.hidden = true;
      const fromFolder = !folder.back.hidden;
      folder.root.hidden = !fromFolder;
      reset.hidden = fromFolder;
      setup.hidden = review.hidden = false;
      d.scrollTop = 0;
      page = Math.ceil(rows.length / size)-1;
      draw();
    };
    worker.postMessage(source);
  }

  const setup = action("Continue to setup", () => {
    const items = selected();
    if (!items.length) throw Error("Select at least one message to continue.");
    if (items.length > 79 || items.some(m => !m.text.trim() || m.text.length > 64000) ||
        items.reduce((n,m) => n + m.text.length, 0) > 120000)
      throw Error("Choose up to 79 messages and 120,000 characters total, with 1–64,000 per message.");
    const messages = items.map(({role,text}) => ({role,text}));
    return () => next({provider, messages}, "", prompt.value);
  });
  setup.hidden = true;
  d.showModal();
}
