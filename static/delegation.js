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

// The planner spends exactly one ordinary session turn. No provider call is
// made when reviewing an existing plan, changing its order or assigning people.
function researchPlanPrompt(objective, taskCount = 5) {
  return [
    "Plan research for this objective: " + objective.trim(),
    "Use this conversation and the supplied workspace as background. Propose exactly " + taskCount +
      " executable tasks for people to review. Do not execute, assign or publish them.",
    "Return Markdown, without a code fence. Begin with a single **Objective:** line.",
    "Number task headings consecutively from 1, using the format ## Task 1 — Short title.",
    "Immediately below each heading write **Depends on:** none or a comma-separated list of earlier task numbers, for example **Depends on:** 1, 2.",
    "Run independent work in parallel. Require only direct prerequisites, and end with an evidence review that depends on the work it needs.",
    "Give each task a self-contained brief, inputs, missing materials, concrete deliverable and a final **Success criteria:** line with a measurable check.",
    "Do not include private identifiers, credentials, private file paths or unverified claims as facts. Do not assume a collaborator can see this chat.",
  ].join("\n\n");
}

function researchPlanAction(session, {dialog, field, delegate}) {
  return button("Plan research", () => {
    const {d, body, action} = dialog("Plan research");
    const latest = session.messages.findLast(m =>
      ["user","assistant"].includes(m.role) && /^#{1,6}\s+\**Task\s*#?\d+\b/im.test(m.text)
    );
    if (latest) {
      const tasks = taskExcerpts(latest.text);
      if (tasks.structured) {
        const review = button("Review existing plan", () => { d.close(); delegate(latest); }, "primary");
        body.append(group("rs-order", el("strong", tasks.parts.length + " tasks in message #" + latest.id),
          el("small", tasks.parts[0].split("\n")[0].slice(0, 120)), review));
      }
    }
    if (session.loop?.active || ["queued", "running"].includes(session.status)) {
      body.append(el("p", "Wait for the current turn to finish before requesting a new plan."));
    } else {
      const objective = field("objective", "Research objective", "textarea", session.title);
      objective.querySelector("textarea").maxLength = 4000;
      body.append(objective,
        field("task_count", "Number of tasks", Array.from({length:11}, (_, i) => [i+2, String(i+2)]), 5),
        el("small", "One turn with " + session.model + " uses your conversation and workspace. Review the proposed order and recipients before publishing anything."),
        el("small", session.connected ? "The plan will appear in this conversation. Choose Delegate from here to review it." :
          "Your agent is disconnected. After queuing, choose Connect agent to run the planner."));
      action(session.connected ? "Generate plan" : "Queue plan", async (v) => {
        if (!v.objective.trim()) throw Error("Describe the research objective.");
        await api("sessions/" + session.id + "/send", {
          text: researchPlanPrompt(v.objective, Number(v.task_count)), turns: 1,
        });
        return () => refresh(true);
      }, latest ? "" : "primary");
    }
    d.showModal();
  }, "", "graph");
}

// References are scoped to the source message. Apply the whole suggestion or
// none of it. A partial or ambiguous mapping must never unlock work silently.
function readPlanDependencies(parts) {
  if (parts.length > 12) return {warning:"Check prerequisites manually for plans with more than 12 tasks."};
  const parser = window.markdownit({maxNesting: 24});
  const numbers = parts.map(p => Number(p.match(/^Task\s*#?(\d+)\b/i)?.[1]));
  const metadata = parts.map(part => {
    const lines = part.split("\n");
    const tokens = parser.parse(part, {});
    const labels = [];
    for (const token of tokens) {
      if (token.type !== "inline" || token.level !== 1 || !token.map) continue;
      for (let i = token.map[0]; i < token.map[1]; i++) {
        const line = lines[i].trim().replace(/\*\*/g, "");
        const match = line.match(/^(?:depends on|prerequisites?|dependencies)\s*:\s*(.*)$/i);
        if (match) labels.push({row:i, value:match[1].trim().replace(/\.$/, "")});
      }
    }
    return labels;
  });
  if (!metadata.some(labels => labels.length)) return null;
  const invalid = {warning:"The suggested prerequisites are ambiguous, missing or circular. Verify the order manually."};
  if (!numbers.every(n => Number.isSafeInteger(n) && n > 0) ||
      new Set(numbers).size !== parts.length) return invalid;
  const edges = [];
  for (const labels of metadata) {
    if (labels.length !== 1) return invalid;
    const value = labels[0]?.value;
    if (/^(none|no prerequisites|n\/a|independent|—|-)$/i.test(value)) {
      edges.push([]);
      continue;
    }
    const ids = value.replace(/\btasks?\s*/gi, "").replace(/#/g, "").split(/\s*,\s*|\s+and\s+/i);
    if (ids.some(id => !/^\d+$/.test(id) || !numbers.includes(Number(id)))) return invalid;
    edges.push([...new Set(ids.map(id => numbers.indexOf(Number(id))))]);
  }
  const pending = new Set(edges.keys());
  while (pending.size) {
    const ready = [...pending].filter(i => edges[i].every(n => !pending.has(n)));
    if (!ready.length) return invalid;
    ready.forEach(i => pending.delete(i));
  }
  return {edges, clean:parts.map((part,i) =>
    part.split("\n").filter((line,j) => j !== metadata[i][0]?.row).join("\n")
  )};
}

function delegateConversation(session, start, excerpt, members, { dialog, field, practice = false, planReview = false }) {
  const { body, d, action, error, actions } = dialog(practice ? "Practice a handoff" : "Delegate from conversation");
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
  // Reference drafts, not positions. Reordering or deselecting a task must never
  // silently redirect a dependency to a different recipient.
  const prerequisites = new Map();
  const hints = new Map(), planWarnings = new Map();
  const summaryOption = !practice && typeof synthesisOption === "function" ? synthesisOption() : null;
  let refreshPlan = () => {};
  function needs(task) {
    if (!prerequisites.has(task)) prerequisites.set(task, new Set());
    return prerequisites.get(task);
  }
  function predecessors(task, ordered) {
    return ordered.flatMap((candidate, index) => needs(task).has(candidate) ? [index + 1] : []);
  }
  function planner() {
    const ordered = [...chosen];
    const root = group("rs-order");
    const totals = el("small");
    totals.setAttribute("aria-live", "polite");
    const preset = (chain) => {
      ordered.forEach((task, i) => {
        needs(task).clear();
        if (chain && i) needs(task).add(ordered[i - 1]);
      });
      refreshPlan();
    };
    root.append(
      group("rs-order-top", el("strong", "Execution order"), totals),
      el("small", "Tasks can start together. Choose prerequisites to wait for accepted results. Approval unlocks a task for pickup without starting an agent."),
      group("actions", button("All in parallel", () => preset(false)),
        button("One at a time", () => preset(true))),
    );
    const selectors = [], rows = [];
    function reaches(start, target, seen = new Set()) {
      if (start === target) return true;
      if (seen.has(start)) return false;
      seen.add(start);
      return [...needs(start)].some(t => reaches(t, target, seen));
    }
    ordered.forEach((task, i) => {
      const row = el("details"), summary = el("summary");
      const name = el("span"), state = el("small");
      summary.append(name, state);
      row.append(summary, el("small", "Wait for acceptance of every checked task. Options that create a cycle are disabled."));
      for (const [j, candidate] of ordered.entries()) {
        if (i === j) continue;
        const label = el("label", null, "rs-check");
        const input = el("input"), title = el("span");
        input.type = "checkbox";
        input.value = j + 1;
        input.onchange = () => {
          if (input.checked) needs(task).add(candidate);
          else needs(task).delete(candidate);
          refreshPlan();
        };
        selectors.push({ task, candidate, j, input, title });
        label.append(input, title);
        row.append(label);
      }
      rows.push({ task, i, name, state });
      root.append(row);
    });
    const caption = (task, i) => {
      const title = compact(task.title || "Untitled", 72);
      const sourceNumber = title.match(/^Task\s*#?(\d+)\b/i);
      return Number(sourceNumber?.[1]) === i + 1 ? title : (i + 1) + " · " + title;
    };
    refreshPlan = () => {
      let ready = 0;
      for (const { task, i, name, state } of rows) {
        name.textContent = caption(task, i);
        const before = predecessors(task, ordered);
        state.textContent = before.length ? "After " + before.join(", ") : "Ready now";
        state.className = before.length ? "rs-wait" : "";
        if (!before.length) ready++;
      }
      totals.textContent = ready + " ready now · " + (ordered.length - ready) + " waiting";
      for (const { task, candidate, j, input, title } of selectors) {
        input.checked = needs(task).has(candidate);
        input.disabled = !input.checked && reaches(candidate, task);
        title.textContent = caption(candidate, j);
      }
    };
    refreshPlan();
    return root;
  }
  const recipients = [
    ["", "Choose a collaborator"],
    ...members.filter((m) => m.id !== session.owner).map((m) => [m.id, m.name + " · #" + m.id]),
    ["project", "Anyone in the project"],
  ];
  const intro = group("rs-body", picker,
    el("small", "Choose tasks from one or more messages. Highlight a passage in the conversation to start with just that text."),
    choices, counter);
  const editor = group("rs-body");
  if (practice) body.append(el("p", "Sample plan · Edit the tasks and try different execution orders. Nothing is saved, sent or run.", "rs-notice"));
  body.append(intro, editor);
  editor.hidden = true;

  function draftFor(m, brief) {
    const key = JSON.stringify([m.id, brief]);
    if (!drafts.has(key)) {
      const line = brief.split("\n")[0].replace(/^#+\s*/, "");
      const title = taskHeading.test(line) ? line : line.match(/^\*\*(.+?)\*\*/)?.[1] || line.split(/\s+—\s+|:\s+/)[0];
      const criteria = brief.match(/(?:^|\n)\s*(?:[-*] )?\**(?:success criteria|deliverables?|acceptance criteria)\**:\**\s*([\s\S]+)/i);
      drafts.set(key, {
        message_id: m.id, title: compact(title.replace(/\*\*/g, ""), 120),
        brief: taskHeading.test(line) && brief.startsWith(line + "\n\n") &&
          line.length <= 120 ? brief.slice(line.length).trim() || brief : brief,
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
  let drafted = false;
  function showSource() {
    const m = turns.find((x) => x.id === Number(source.value));
    const selected = m === start && excerpt;
    const { parts, structured } = selected ? { parts: [excerpt] } : taskExcerpts(m.text);
    choices.replaceChildren();
    const plans = structured && !practice ? readPlanDependencies(parts) : null;
    const planDrafts = parts.slice(0, 100).map((part, i) => {
      const draft = draftFor(m, plans?.clean?.[i] || part);
      if (plans?.warning) planWarnings.set(draft, plans.warning);
      return draft;
    });
    if (plans?.edges) planDrafts.forEach((draft,i) => hints.set(draft,plans.edges[i].map(j => planDrafts[j])));
    if (structured && !practice && m === start && !drafted && (plans || planReview) && parts.length <= 12)
      planDrafts.forEach(draft => chosen.add(draft));
    drafted = true;
    const add = (brief, label, draft = draftFor(m, brief)) => {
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
        else {
          chosen.delete(draft);
          prerequisites.delete(draft);
          for (const links of prerequisites.values()) links.delete(draft);
        }
        count();
      };
      const row = el("label", null, "rs-check");
      row.append(input, el("span", label || compact(brief, 260)));
      choices.append(row);
    };
    planDrafts.forEach((draft,i) => {
      const part = parts[i];
      add(part, structured ? part.split("\n")[0] : null, draft);
    });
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
      control.oninput = () => {
        draft[name] = control.value;
        if (name === "title") refreshPlan();
      };
      card.append(box);
    }
    if (!practice && typeof capacity !== "undefined" && capacity.mount) {
      const suggestions = group("rs-matching");
      card.append(suggestions);
      capacity.mount(suggestions, { harness: session.harness, model: session.model, cpu_cores: 1,
        memory_mib: 256, text: draft.title + "\n" + draft.brief }, id => {
        const select = card.querySelector('[name=assignee_id]');
        if (![...select.options].some(opt => opt.value === String(id))) return;
        select.value = String(id);
        select.dispatchEvent(new Event("input", {bubbles:true}));
      });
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
      const notices = new Set();
      let suggestions = false;
      for (const draft of chosen) {
        if (planWarnings.has(draft)) notices.add(planWarnings.get(draft));
        const before = hints.get(draft);
        if (!before) continue;
        if (before.some(dep => !chosen.has(dep))) notices.add("Some prerequisites were left out. Include them or confirm their results are available.");
        if (!prerequisites.has(draft)) {
          prerequisites.set(draft, new Set(before.filter(dep => chosen.has(dep))));
          if (before.length) suggestions = true;
        }
      }
      const confirmation = el("label", null, "rs-check");
      if (notices.size) {
        const confirm = el("input");
        confirm.type = "checkbox";
        confirm.required = true;
        confirmation.append(confirm, el("span", "I checked the prerequisites and execution order."));
      }
      editor.replaceChildren(
        ...(suggestions ? [el("small", "Suggested prerequisites applied. Check the execution order before publishing.")] : []),
        ...Array.from(notices, note => el("p", note, "rs-notice")),
        ...(notices.size ? [confirmation] : []),
        ...(chosen.size > 1 ? [planner()] : []),
        el("p", "Each recipient gets the brief below. No original chat or files are attached." +
          (chosen.size > 1 ? " Dependent tasks see prerequisite IDs and acceptance status. You can share a separate summary at review." : ""), "rs-notice"),
        ...Array.from(chosen, edit),
        ...(summaryOption ? [summaryOption] : []),
      );
      send.textContent = practice ? "Finish practice" : chosen.size === 1 ? "Publish task" : "Publish " + chosen.size + " tasks";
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
    if (practice) return;
    if (editor.hidden || !chosen.size) throw Error("Review the selected tasks first.");
    const tasks = Array.from(chosen, (task) => {
      if (!task.assignee_id) throw Error("Choose a recipient for each task.");
      if (task.brief.length > 24000) throw Error("Shorten the brief to 24,000 characters.");
      const before = predecessors(task, [...chosen]);
      return { ...task, ...(before.length ? {depends_on: before} : {}), assignee_id: task.assignee_id === "project" ? "project" : Number(task.assignee_id) };
    });
    const synthesize = !!summaryOption?.querySelector("input[type=checkbox]")?.checked;
    const payload = JSON.stringify({tasks, synthesize});
    if (previous !== payload) key = crypto.randomUUID();
    previous = payload;
    await api("handoffs/delegate", { session_id: session.id, tasks, request_key: key, ...(synthesize ? {synthesize:true} : {}) });
    return async () => {
      toast((tasks.length === 1 ? "Task published" : tasks.length + " tasks published") + " · Track progress in Sent by you");
      await refresh(true);
    };
  });
  if (excerpt) chosen.add(draftFor(start, excerpt));
  if (practice) {
    let previousTask;
    for (const [index, part] of taskExcerpts(start.text).parts.entries()) {
      const draft = draftFor(start, part);
      draft.assignee_id = String(members[index].id);
      draft.brief = draft.brief.split("**Success criteria:**")[0].trim();
      if (previousTask) needs(draft).add(previousTask);
      chosen.add(draft);
      previousTask = draft;
    }
  }
  showSource();
  toggle(practice || (planReview && chosen.size > 0));
  d.showModal();
}
