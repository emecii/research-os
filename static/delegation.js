"use strict";

// Use source line ranges so a task keeps its nested requirements and code blocks.
// Parsing never contacts a provider or interprets model output as HTML.
const taskHeading = /^Task\s*#?\d+\b/i;
function taskExcerpts(source) {
  const lines = source.replace(/\r\n?/g, "\n").split("\n");
  const tokens = window.markdownit({ maxNesting: 24 }).parse(source, {});
  const headings = tokens.filter((t) => t.type === "heading_open" && !t.level);
  // A numbered task heading owns everything up to the next peer or higher
  // heading, including its tables, nested checklists and search terms.
  const titleOf = (h) => lines[h.map[0]].replace(/^#{1,6}\s+/, "")
    .replace(/\*\*/g, "").replace(/\s+#+$/, "").trim();
  const tasks = headings.filter((h) => taskHeading.test(titleOf(h)));
  if (tasks.length) {
    const context = lines.slice(0, tasks[0].map[0]).filter((line) =>
      /^(?:objective|(?:proposed )?timeframe)\s*:/i.test(line.replace(/\*\*/g, "").trim())
    ).join("\n");
    const parts = tasks.map((h) => {
      const end = headings.find((other) =>
        other.map[0] > h.map[0] && (other.tag <= h.tag || taskHeading.test(titleOf(other)))
      )?.map[0] ?? lines.length;
      const body = lines.slice(h.map[1], end).join("\n").trim();
      return [titleOf(h), context, body].filter(Boolean).join("\n\n");
    });
    return { parts, structured: true };
  }
  const items = tokens.filter((t) => t.type === "list_item_open" && t.level === 1);
  const parts = [];
  for (const item of items) {
    const [start, end] = item.map;
    const body = lines.slice(start, end).join("\n").trim()
      .replace(/^(?:[-+*]|\d+[.)])\s+/, "");
    if (!/^\[[xX]\]\s/.test(body)) parts.push(body.replace(/^\[ \]\s+/, ""));
  }
  if (!items.length) {
    for (const [i, h] of headings.entries()) {
      const end = headings[i + 1]?.map[0] ?? lines.length;
      if (i === 0 && headings.length > 1 && !lines.slice(h.map[1], end).join("").trim())
        continue;
      parts.push(lines.slice(h.map[0], end).join("\n").replace(/^#+\s*/, ""));
    }
  }
  if (!parts.length) parts.push(source);
  return { parts: [...new Set(parts.map((t) => t.trim()).filter(Boolean))], structured: false };
}

function delegateConversation(session, start, excerpt, members, { dialog, field }) {
  const { body, d, action, error, actions } = dialog("Delegate from conversation");
  d.classList.add("rs-delegation");
  const turns = session.messages.filter((m) => ["user", "assistant"].includes(m.role)).reverse();
  const compact = (str, n) => {
    const line = str.replace(/\s+/g, " ").trim();
    return line.length > n ? line.slice(0, n - 1) + "…" : line;
  };
  const sources = turns.map((m) => [
    m.id, "#" + m.id + (m.role === "user" ? " · You · " : " · Agent · ") + compact(m.text, 65),
  ]);
  const picker = field("source", "Conversation message", sources, start.id);
  const source = picker.querySelector("select");
  const choices = group("rs-candidates");
  const counter = el("strong");
  const drafts = new Map();
  const chosen = new Set();
  const recipients = [
    ["", "Choose a collaborator"],
    ...members.filter((m) => m.id !== session.owner).map((m) => [m.id, m.name + " · #" + m.id]),
    ["project", "Anyone in the project"],
  ];
  const intro = group("rs-body", picker,
    el("small", "Choose tasks from one or more messages. Highlight a passage in the conversation to start with just that text."),
    choices, counter);
  const editor = group("rs-body");
  body.append(intro, editor);
  editor.hidden = true;

  function draftFor(m, brief) {
    const key = JSON.stringify([m.id, brief]);
    if (!drafts.has(key)) {
      const line = brief.split("\n")[0].replace(/^#+\s*/, "");
      const title = taskHeading.test(line) ? line : line.match(/^\*\*(.+?)\*\*/)?.[1] || line.split(/\s+—\s+|:\s+/)[0];
      const criteria = brief.match(/(?:^|\n)\s*(?:[-*] )?\**(?:success criteria|deliverables?|acceptance criteria)\**:\**\s*([\s\S]+)/i);
      drafts.set(key, {
        message_id: m.id, title: compact(title.replace(/\*\*/g, ""), 120), brief,
        criteria: criteria?.[1]?.trim().slice(0, 8000) ||
          "Return the requested work with supporting evidence, limitations and any unresolved questions.",
        assignee_id: "",
      });
    }
    return drafts.get(key);
  }
  function count() {
    counter.textContent = chosen.size + (chosen.size === 1 ? " task selected" : " tasks selected");
    next.disabled = !chosen.size;
  }
  function showSource() {
    const m = turns.find((x) => x.id === Number(source.value));
    const selected = m === start && excerpt;
    const { parts, structured } = selected ? { parts: [excerpt] } : taskExcerpts(m.text);
    choices.replaceChildren();
    const add = (brief, label) => {
      const draft = draftFor(m, brief);
      const input = el("input");
      input.type = "checkbox";
      input.checked = chosen.has(draft);
      input.onchange = () => {
        error.textContent = "";
        if (input.checked && chosen.size === 12) {
          input.checked = false;
          error.textContent = "Choose up to 12 tasks at a time.";
          return;
        }
        if (input.checked) chosen.add(draft);
        else chosen.delete(draft);
        count();
      };
      const row = el("label", null, "rs-check");
      row.append(input, el("span", label || compact(brief, 260)));
      choices.append(row);
    };
    for (const part of parts.slice(0, 100))
      add(part, structured ? part.split("\n")[0] : null);
    if (parts.length > 100) choices.append(el("small", "Showing the first 100 items. Highlight a later passage in the conversation to delegate it."));
    if (!structured && !selected && !parts.includes(m.text.trim()))
      add(m.text, "Use the entire message as one task");
    count();
  }
  source.onchange = showSource;

  function edit(draft, index) {
    const card = group("rs-task-card",
      el("strong", "Task " + (index + 1) + " · Message #" + draft.message_id));
    if (draft.brief.trim() === draft.title.trim())
      card.append(el("p", "This brief only repeats the title. Add the question, evidence and expected outcome before sharing.", "rs-notice"));
    for (const [name, label, kind, limit] of [
      ["title", "Task title", "text", 180],
      ["assignee_id", "Assign to", recipients],
      ["brief", "Research brief", "textarea", 24000],
      ["criteria", "Success criteria", "textarea", 8000],
    ]) {
      const box = field(name, label, kind, draft[name]);
      const control = box.querySelector("input,textarea,select");
      if (limit) control.maxLength = limit;
      if (name === "criteria") control.rows = 2;
      control.oninput = () => { draft[name] = control.value; };
      card.append(box);
    }
    // Copy context into the editable brief so removing a sentence really removes it.
    const context = el("details");
    const pick = field("context", "Source message", [["", "Choose a message"], ...sources], "", false);
    const select = pick.querySelector("select");
    const extract = field("excerpt", "Excerpt to include", "textarea", "", false);
    const snippet = extract.querySelector("textarea");
    const add = button("Append to brief", () => {
      const brief = card.querySelector('[name="brief"]');
      const merged = brief.value + "\n\n## Context\n\n" + snippet.value.trim();
      if (merged.length > brief.maxLength) {
        error.textContent = "Shorten the excerpt to fit the 24,000 character brief.";
        return;
      }
      brief.value = draft.brief = merged;
      select.value = snippet.value = "";
      context.open = false;
      add.disabled = true;
      error.textContent = "";
      update();
    });
    add.disabled = true;
    snippet.oninput = () => { add.disabled = !snippet.value.trim(); };
    select.onchange = () => {
      snippet.value = turns.find((m) => m.id === Number(select.value))?.text || "";
      snippet.oninput();
    };
    context.append(el("summary", "Add context from another message"), pick, extract, add);
    card.append(context);
    const preview = el("details");
    const content = el("pre", "", "rs-plain");
    const update = () => {
      content.textContent = "# " + draft.title.trim() + "\n\n" + draft.brief.trim() +
        "\n\n## Success criteria\n\n" + draft.criteria.trim();
    };
    preview.append(el("summary", "Preview research.md"), content);
    update();
    card.addEventListener("input", update);
    card.append(preview);
    return card;
  }
  function toggle(review) {
    error.textContent = "";
    intro.hidden = next.hidden = review;
    editor.hidden = back.hidden = send.hidden = !review;
    if (review) {
      editor.replaceChildren(
        el("p", "Each recipient gets only their task below. No original messages, files or other tasks are attached.", "rs-notice"),
        ...Array.from(chosen, edit),
      );
      send.textContent = chosen.size === 1 ? "Publish task" : "Publish " + chosen.size + " tasks";
    } else {
      editor.replaceChildren();
      count();
    }
    d.scrollTop = 0;
  }
  const back = button("Back", () => toggle(false));
  const next = button("Review tasks", () => toggle(true), "primary");
  actions.append(back, next);
  let key, previous;
  const send = action("Publish tasks", async () => {
    if (editor.hidden || !chosen.size) throw Error("Review the selected tasks first.");
    const tasks = Array.from(chosen, (task) => {
      if (!task.assignee_id) throw Error("Choose a recipient for each task.");
      if (task.brief.length > 24000) throw Error("Shorten the brief to 24,000 characters.");
      return { ...task, assignee_id: task.assignee_id === "project" ? "project" : Number(task.assignee_id) };
    });
    const payload = JSON.stringify(tasks);
    if (previous !== payload) key = crypto.randomUUID();
    previous = payload;
    await api("handoffs/delegate", { session_id: session.id, tasks, request_key: key });
    return async () => {
      toast((tasks.length === 1 ? "Task published" : tasks.length + " tasks published") + " · Track progress in Sent by you");
      await refresh(true);
    };
  });
  if (excerpt) chosen.add(draftFor(start, excerpt));
  showSource();
  toggle(false);
  d.showModal();
}
