"use strict";
const researchSessions = (() => {
  let host,
    data,
    inbox = false,
    currentId = 0;
  const drafts = new Map();
  const studio = () => window.studioUI?.enabled() ? window.studioUI : null;
  const titleOf = {
    codex: "Codex",
    claude: "Claude Code",
    custom: "Custom agent",
  };
  const busy = (s) =>
    !!s.loop?.active || ["running", "queued"].includes(s.status);
  const field = (name, label, type = "text", value = "", required = true) => {
    const box = el("label", label);
    const control = el(
      type === "textarea"
        ? "textarea"
        : Array.isArray(type)
          ? "select"
          : "input",
    );
    if (Array.isArray(type))
      for (const [v, l] of type) control.add(new Option(l, v));
    else if (type === "textarea") control.rows = 4;
    else control.type = type;
    control.name = name;
    control.value = value;
    control.required = required;
    box.append(control);
    return box;
  };
  const text = (str) => renderResearchText(str);
  const fileSize = (f) =>
    new Blob([f.content]).size.toLocaleString() + " bytes";
  const nameOf = (s) => titleOf[s.harness] || s.harness;
  const tag = (str) => el("span", str, "ref");
  function download(name, content) {
    const a = el("a");
    a.download = name;
    a.href = URL.createObjectURL(
      new Blob([content], { type: "text/plain;charset=utf-8" }),
    );
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }
  function dialog(title) {
    const d = el("dialog", null, "rs-dialog"),
      f = el("form"),
      error = el("div", null, "error");
    const actions = group("rs-submit");
    const body = group("rs-body");
    const close = button("Cancel", () => d.close());
    actions.append(close);
    error.setAttribute("role", "alert");
    d.setAttribute("aria-label", title);
    f.append(el("h2", title), body, error, actions);
    f.autocomplete = "off";
    d.append(f);
    d.onclose = () => d.remove();
    document.body.append(d);
    let pending = false;
    d.oncancel = (e) => {
      if (pending) e.preventDefault();
    };
    function action(label, fn, cls = "primary") {
      const b = submit(label, cls);
      b.addEventListener("click", () => {
        error.textContent = "";
      });
      b.run = fn;
      actions.append(b);
      return b;
    }
    f.onsubmit = async (e) => {
      e.preventDefault();
      if (pending || !e.submitter?.run) return;
      pending = true;
      error.textContent = "";
      const formData = new FormData(f);
      const controls = [...f.elements].filter((x) => !x.disabled);
      controls.forEach((x) => (x.disabled = true));
      try {
        const after = await e.submitter.run(
          Object.fromEntries(formData),
          formData,
        );
        d.close();
        if (typeof after === "function") await after();
      } catch (err) {
        if (!d.open) toast(err.message);
        else {
          error.textContent = err.message;
          error.scrollIntoView({ block: "nearest" });
        }
      } finally {
        controls.forEach((x) => (x.disabled = false));
        pending = false;
      }
    };
    return { body, action, d, f, close, error, actions };
  }
  function selectSession(id) {
    currentId = Number(id);
    inbox = false;
    const url = new URL(location.href);
    url.searchParams.set("session", currentId);
    history.replaceState(null, "", url);
  }
  async function visit(session) {
    selectSession(session.id);
    if (data.sessions.some((s) => s.id === session.id)) paint();
    else await refresh(true);
  }
  function start(handoff, imported, title, question) {
    const { body, action, d, f } = dialog(
      handoff ? "Continue research" : imported ? "Continue imported session" : "New research",
    );
    if (handoff)
      body.append(
        group(
          "rs-notice",
          el("strong", handoff.title),
          el(
            "span",
            studio()
              ? "You will start your own copy on the lab server. The sender sees pickup and agent status."
              : "You will start your own copy. The sender sees pickup and agent status. Your messages and drafts stay private unless you share them.",
          ),
        ),
      );
    else body.append(field("title", "Research title"));
    const preferred = handoff ? "claude" : imported?.provider || "codex";
    const harness = imported || handoff ? preferred : studio()?.recommended(preferred) ?? preferred;
    if (imported) {
      f.elements.title.value = "Imported " + titleOf[imported.provider] + " session";
      if (studio()) body.append(el("small", imported.messages.length + " selected messages from " +
        titleOf[imported.provider] + ". Import creates a separate copy. Leave the question blank to save the text without asking the agent to respond."));
      else body.append(el("small", imported.messages.length + " selected messages from " + titleOf[harness] +
        ". Saving stores this text on your lab server, where administrators can read it. Your next agent receives this context when you send a question. Leave the question blank to save only."));
    }
    body.append(
      group(
        "rs-pair",
        field("harness", "Research agent", Object.entries(titleOf), harness),
        field(
          "model",
          "Model ID",
          "text",
          harness === "claude" ? "sonnet" : "gpt-6.3-astra",
        ),
      ),
      field(
        "prompt",
        handoff ? "First follow-up (optional)" : "Research question (optional)",
        "textarea",
        "",
        false,
      ),
      group(
        "rs-pair",
        field(
          "mode",
          "Session mode",
          [
            ["interactive", "Interactive"],
            ["autonomous", "Autonomous chat"],
          ],
          "interactive",
        ),
        field(
          "turns",
          "Agent turns",
          [1, 2, 3, 4].map((n) => [n, n + " turn" + (n === 1 ? "" : "s")]),
          2,
        ),
      ),
      ...(studio() ? [] : [el("small", desktopLaunch.intro())]),
    );
    const fields = f.elements;
    if (title && !handoff) fields.title.value = title;
    if (question) fields.prompt.value = question;
    fields.prompt.placeholder = "What should the agent investigate?";
    fields.harness.onchange = () => {
      fields.model.value =
        { claude: "sonnet", codex: "gpt-6.3-astra" }[fields.harness.value] ||
        "";
    };
    fields.mode.onchange = () => {
      fields.turns.parentElement.hidden = fields.mode.value === "interactive";
    };
    fields.mode.onchange();
    studio()?.setup(body, fields, imported);
    const launch = desktopLaunch.configure(body, fields);
    action(handoff ? "Start branch" : imported ? "Import session" : "Start research", async (v) => {
      if (imported) {
        v.imported = imported;
        if (v.prompt.trim() && imported.messages.length >= 80)
          throw Error("Save without a follow-up, or select at most 79 messages to include a new question.");
        if (new Blob([JSON.stringify(v)]).size > 512 * 1024 ||
            imported.messages.reduce((n,m) => n + m.text.length, v.prompt.length) > 128000)
          throw Error("Your selection and question are too long. Shorten the question or import fewer messages.");
      }
      if (v.mode === "interactive") delete v.turns;
      else v.turns = Number(v.turns);
      if (!v.prompt.trim()) delete v.prompt;
      const s = await api(
        handoff ? "handoffs/" + handoff.id + "/continue" : "sessions",
        v,
      );
      return async () => {
        await visit(s);
        await launch(s);
      };
    });
    d.showModal();
  }
  function editFile(s, record) {
    const { body, d, f, action, error } = dialog(
      record ? "Workspace file" : "Add file",
    );
    if (!record) {
      const browse = el("input");
      browse.type = "file";
      browse.setAttribute("aria-label", "Upload a text file");
      browse.onchange = async () => {
        const file = browse.files[0];
        if (!file) return;
        try {
          if (file.size > 256000) throw Error("Choose a smaller text file.");
          const contents = new TextDecoder("utf-8", { fatal: true }).decode(
            await file.arrayBuffer(),
          );
          if (contents.includes("\0") || contents.length > 64000)
            throw Error("Choose a UTF-8 text file up to 64,000 characters.");
          f.elements.namedItem("name").value = file.name;
          f.elements.content.value = contents;
          error.textContent = "";
        } catch (err) {
          error.textContent = err.message;
        }
      };
      body.append(
        el(
          "small",
          "Upload a UTF-8 text file or write a new file below. Files are sent to the connected agent.",
        ),
        browse,
      );
    }
    body.append(
      field("name", "File name", "text", record?.name),
      field("content", "Contents", "textarea", record?.content),
    );
    const name = f.elements.namedItem("name"),
      content = f.elements.content;
    name.placeholder = "proof.tex";
    name.readOnly = !!record;
    content.rows = 10;
    content.maxLength = 64000;
    content.className = "rs-code";
    if (record) {
      if (/\.(md|markdown|tex)$/i.test(record.name)) {
        const preview = el("details");
        preview.append(el("summary", "Preview"));
        const rendered = group("");
        preview.append(rendered);
        preview.ontoggle = () => {
          if (preview.open) rendered.replaceChildren(text(content.value));
        };
        content.oninput = () => {
          preview.open = false;
        };
        body.append(preview);
      }
      body.append(
        button(
          "Download",
          () => download(record.name, content.value),
          "",
          "download",
        ),
      );
      if (!busy(s))
        action(
          "Remove file",
          async () => {
            if (!confirm("Remove " + record.name + " from this workspace?"))
              throw Error("File kept.");
            await api("sessions/" + s.id + "/remove-file", {
              name: record.name,
            });
            return () => refresh(true);
          },
          "",
        );
    }
    if (busy(s)) content.readOnly = true;
    else
      action("Save file", async (v) => {
        if (!record && s.files.some((file) => file.name === v.name.trim()))
          throw Error("This file exists. Open it to edit its contents.");
        await api("sessions/" + s.id + "/file", v);
        return () => refresh(true);
      });
    d.showModal();
  }
  function checks(name, items) {
    const box = group("rs-picker");
    for (const [value, caption] of items) {
      const c = el("input");
      c.type = "checkbox";
      c.name = name;
      c.value = value;
      const label = el("label", null, "rs-check");
      label.append(c, el("span", caption));
      box.append(label);
    }
    return box;
  }
  const selectedFiles = (s) =>
    checks(
      "files",
      s.files.map((f) => [f.name, f.name + " · " + fileSize(f)]),
    );
  function fromHistory(s, message, excerpt, planReview = false) {
    delegateConversation(s, message, excerpt, data.members, { dialog, field, planReview });
  }
  function delegate(s) {
    const { body, d, action, f } = dialog("Delegate research");
    const latest = s.messages.findLast((m) => m.role !== "system");
    if (latest) {
      body.append(button("Choose tasks from conversation", () => {
        d.close();
        fromHistory(s, latest);
      }, "", "graph"), tag("Or write a brief"));
    }
    body.append(
      field("title", "Task title", "text", s.title),
      field("criteria", "Success criteria", "textarea"),
      el(
        "small",
        "Only the selected messages and files will accompany the brief. Check for sensitive material before sharing.",
      ),
    );
    f.elements.criteria.placeholder =
      "What must the collaborator show or rule out?";
    if (s.messages.length)
      body.append(
        tag("Conversation"),
        checks(
          "message_ids",
          s.messages.map((m) => [
            m.id,
            (m.role === "user"
              ? "You"
              : m.role === "assistant"
                ? nameOf(s)
                : "System") +
              " · " +
              m.text.slice(0, 160) +
              (m.text.length > 160 ? "…" : ""),
          ]),
        ),
      );
    if (s.files.length) body.append(tag("Files"), selectedFiles(s));
    action("Generate brief", async (v, fd) => {
      const selection = {
        title: v.title,
        criteria: v.criteria,
        session_id: s.id,
        message_ids: fd.getAll("message_ids").map(Number),
        files: fd.getAll("files"),
      };
      const draft = await api("handoffs/draft", selection);
      return () => publish(null, selection, draft);
    });
    d.showModal();
  }
  function publish(checkpoint, selection, draft) {
    const { body, d, action, f } = dialog(
      checkpoint ? "Publish checkpoint" : "Review handoff",
    );
    const cp = checkpoint || selection;
    body.append(el("strong", cp.title), el("p", cp.criteria));
    if (!checkpoint) {
      body.append(field("markdown", "research.md", "textarea", draft.markdown));
      f.elements.markdown.rows = 9;
      f.elements.markdown.className = "rs-code";
    } else body.append(text(cp.markdown));
    const messages = checkpoint
      ? cp.messages.length
      : selection.message_ids.length;
    const files = checkpoint ? cp.files.map((f) => f.name) : selection.files;
    body.append(
      el(
        "small",
        "Shared in full, even if you edit the brief · " +
          messages +
          " messages · " +
          (files.length ? files.join(", ") : "No files"),
      ),
      field(
        "assignee_id",
        "Assign to",
        [
          ["", "Choose who can access this task"],
          ["project", "Anyone in the project"],
          ...data.members.map((m) => [m.id, m.name + " · #" + m.id]),
        ],
        "",
        false,
      ),
    );
    let stored = checkpoint;
    async function save(v) {
      if (
        !stored ||
        (v.markdown !== undefined && stored.markdown !== v.markdown)
      )
        stored = await api("handoffs/checkpoints", {
          ...selection,
          source_digest: draft.digest,
          markdown: v.markdown,
        });
      return stored;
    }
    if (!checkpoint)
      action(
        "Save checkpoint",
        async (v) => {
          await save(v);
          return async () => {
            toast("Private checkpoint saved");
            await refresh(true);
          };
        },
        "",
      );
    action("Publish task", async (v) => {
      if (!v.assignee_id)
        throw Error(
          "Choose a collaborator or explicitly share with the project.",
        );
      const saved = await save(v);
      await api("handoffs", {
        checkpoint_id: saved.id,
        assignee_id: v.assignee_id === "project" ? null : Number(v.assignee_id),
      });
      return async () => {
        toast("Task published · Track progress in Sent by you");
        await refresh(true);
      };
    });
    d.showModal();
  }
  function evidence(file) {
    const row = el("details");
    row.append(
      el("summary", file.name + " · " + fileSize(file)),
      el("pre", file.content),
      el("small", "SHA-256 · " + file.sha256),
      button(
        "Download",
        () => download(file.name, file.content),
        "",
        "download",
      ),
    );
    return row;
  }
  function shareUpdate(h) {
    const { body, d, action, f } = dialog("Share progress");
    body.append(
      el("strong", h.title),
      field("note", "Latest update", "textarea", h.progress?.[0]?.note || ""),
      el("small", "Only the sender sees this update. It replaces your previous note. Your conversation and files stay private."),
    );
    f.elements.note.maxLength = 1000;
    f.elements.note.placeholder = "What have you checked? What remains or is blocked?";
    action("Share update", async ({ note }) => {
      await api("handoffs/" + h.id + "/progress", { note });
      return () => refresh(true);
    });
    d.showModal();
  }
  function acceptanceGate(h) {
    const waiting = h.dependencies.filter(dep => !dep.accepted);
    const locked = h.ready === false;
    const label = locked ? "Waiting for acceptance" :
      h.branches.length ? "Prerequisites accepted" : "Ready to start";
    const gate = group("rs-gate" + (locked ? " rs-wait" : ""), el("strong", label));
    gate.dataset.id = h.id;
    if (locked)
      gate.append(el("small", waiting.length + " of " + h.dependencies.length +
        " pending. This task unlocks when the owner accepts all prerequisites."));
    for (const dep of h.dependencies) {
      const caption = (dep.accepted ? "Accepted" : "Waiting") + " · Handoff #" +
        dep.id + (dep.title ? " · " + dep.title : "");
      if (!dep.summary) gate.append(el("small", caption));
      else {
        const detail = el("details");
        detail.append(el("summary", caption + " · Shared summary"), el("p", dep.summary, "rs-plain"));
        gate.append(detail);
      }
    }
    return gate;
  }
  function progress(h) {
    const box = group("rs-progress");
    box.dataset.id = h.id;
    if (h.downstream_count || h.dependencies?.length) {
      const next = h.downstream_count;
      box.append(el("small", "Handoff #" + h.id + (next ?
        " · " + next + (next === 1 ? " dependent task" : " dependent tasks") : "")));
    }
    if (h.dependencies?.length) box.append(acceptanceGate(h));
    if (h.ready === false) return box;
    const people = (h.progress || []).filter((p) => !p.own_copy);
    if (!people.length)
      box.append(el("strong", "Not taken"), el("small",
        h.assignee ? "Waiting for " + h.assignee + " to start." : "Open to anyone in the project."));
    const states = {
      taken: "Taken · no active chat turn", queued: "Queued", running: "Agent running",
      failed: "Agent failed", interrupted: "Agent disconnected", stopped: "Stopped",
      review: "Ready for review", accepted: "Accepted", revise: "Changes requested",
    };
    for (const p of people) {
      const status = p.review || p.state;
      const person = group("rs-person",
        el("strong", p.name + " · " + states[status]),
        el("small", "Picked up " + date(p.started_at)),
      );
      if (p.review === "revise" && ["queued", "running"].includes(p.state))
        person.append(el("small", states[p.state]));
      if (p.note) person.append(el("small", "Update · " + date(p.note_at)), el("p", p.note, "rs-plain"));
      box.append(person);
    }
    if (h.progress?.some((p) => p.own_copy))
      box.append(el("small", "Your own copy does not count as collaborator pickup."));
    return box;
  }
  function inspect(cp, handoff) {
    const { d, body, actions, close } = dialog(cp.title);
    close.textContent = "Close";
    if (handoff?.mine) {
      body.append(progress(handoff));
      for (const result of [...handoff.contributions].reverse())
        body.append(contributionButton(handoff, result, () => d.close()));
    } else if (handoff?.dependencies?.length) body.append(acceptanceGate(handoff));
    body.append(
      el("small", "Research OS saved this task brief for " + cp.author + ". Downloading it saves a Markdown file. It does not start work."),
      el(
        "small",
        "Checkpoint #" +
          cp.id +
          " · " +
          cp.author +
          " · " +
          date(cp.created_at),
      ),
      text(cp.markdown),
      el("small", "SHA-256 · " + cp.digest),
    );
    if (cp.criteria && !cp.markdown.includes(cp.criteria))
      body.append(tag("Success criteria"), el("p", cp.criteria, "rs-plain"));
    body.append(
      button(
        "Download research.md",
        () => download("research.md", cp.markdown),
        "",
        "download",
      ),
    );
    if (cp.messages.length) {
      const msgs = el("details");
      msgs.append(el("summary", cp.messages.length + " shared messages"));
      for (const m of cp.messages)
        msgs.append(el("small", m.role + " · " + date(m.at)), text(m.text));
      body.append(msgs);
    }
    body.append(...cp.files.map(evidence));
    if (handoff) {
      actions.append(continueButton(handoff, () => d.close()));
    } else
      actions.append(
        button(
          "Publish task",
          () => {
            d.close();
            publish(cp);
          },
          "primary",
        ),
      );
    d.showModal();
  }
  function contribution(s, h) {
    const { body, d, f, action } = dialog("Submit contribution");
    body.append(
      group(
        "rs-notice",
        el("strong", h.title),
        el("span", h.checkpoint.criteria),
      ),
      field("summary", "Contribution summary", "textarea"),
      el(
        "small",
        "The task owner receives your summary and the files you select. Your private conversation stays in this session.",
      ),
    );
    f.elements.summary.rows = 7;
    f.elements.summary.placeholder =
      "Describe the result, supporting evidence, limitations and open questions.";
    const last = s.messages.filter((x) => x.role === "assistant").at(-1);
    if (last) {
      const document = s.files.find(file => last.text.trim() === "Updated file: " + file.name);
      const source = document ? document.content : last.text;
      if (document) body.append(el("small",
        "The reply is in a file. Review its current contents in the summary before sharing. The original file stays private unless selected below."));
      body.append(
        button(document ? "Use " + document.name + " as summary" : "Use latest reply", () => {
          if (
            !f.elements.summary.value.trim() ||
            confirm("Replace your current summary?")
          ) {
            f.elements.summary.value = source;
            f.elements.summary.focus();
          }
        }),
      );
    }
    if (s.files.length) body.append(tag("Include files"), selectedFiles(s));
    action("Submit for review", async (v, fd) => {
      await api("handoffs/" + h.id + "/submit", {
        session_id: s.id,
        summary: v.summary,
        files: fd.getAll("files"),
      });
      return async () => {
        toast("Contribution submitted");
        await refresh(true);
      };
    });
    d.showModal();
  }
  function review(h, c) {
    const { d, body, f, action, close } = dialog("Contribution #" + c.id);
    body.append(
      el("small", c.author + " · " + date(c.created_at) + " · " + c.status),
      group(
        "rs-notice",
        el("strong", h.title),
        el("span", h.checkpoint.criteria),
      ),
      text(c.summary),
      ...c.files.map(evidence),
      el("small", "SHA-256 · " + c.digest),
    );
    if (c.note)
      body.append(el("strong", "Review note"), el("p", c.note, "rs-plain"));
    if (c.status === "review" && h.mine) {
      body.append(
        el(
          "small",
          "Accepting adds the contribution and its files to your original session. Your agent can read them on the next turn.",
        ),
        field("note", "Review note", "textarea", "", false),
      );
      f.elements.note.placeholder = "Required when requesting changes";
      const release = h.downstream_count > 0 && !h.released;
      if (release) {
        body.append(group("rs-gate",
          el("strong", "Pass context to dependent tasks"),
          el("span", "Accepting satisfies this prerequisite for " + h.downstream_count +
            (h.downstream_count === 1 ? " task." : " tasks.")),
          el("small", "Recipients · " + h.downstream_audiences.join(", ")),
          field("shared_summary", "Summary to share on acceptance (optional)", "textarea", "", false),
          el("small", "Only this text goes to the next collaborators and their agents. Leave it blank to share acceptance status only. The first accepted result fixes this summary for the plan."),
        ));
        f.elements.shared_summary.maxLength = 4000;
      }
      for (const [decision, title] of [
        ["revise", "Request changes"],
        ["accept", "Accept contribution"],
      ]) {
        action(
          title,
          async (v) => {
            if (decision === "revise" && !v.note.trim())
              throw Error("Describe what needs to change.");
            await api("handoffs/" + h.id + "/review", {
              contribution_id: c.id,
              decision,
              ...(decision === "accept" && release && v.shared_summary.trim()
                ? {shared_summary: v.shared_summary.trim()} : {}),
              note: v.note,
            });
            return async () => {
              toast(
                decision === "accept"
                  ? "Contribution accepted"
                  : "Changes requested",
              );
              await refresh(true);
            };
          },
          decision === "accept" ? "primary" : "",
        );
      }
    } else close.textContent = "Close";
    d.showModal();
  }
  function continueButton(h, close = () => {}) {
    if (h.ready === false) {
      const blocked = button("Waiting for prerequisites", () => {});
      blocked.disabled = true;
      blocked.dataset.waiting = h.id;
      return blocked;
    }
    const branch = data.sessions.find((s) => s.parent?.handoff_id === h.id);
    return button(
      branch ? "Resume branch" : h.mine ? "Start my own copy" : "Continue research",
      () => {
        close();
        if (branch) visit(branch);
        else start(h);
      },
      h.mine ? "" : "primary",
      "run",
    );
  }
  function contributionButton(h, c, close = () => {}) {
    const pending = h.mine && c.status === "review";
    return button(
      pending
        ? "Review contribution"
        : {
            review: "In review",
            accepted: "Accepted",
            revise: "Changes requested",
          }[c.status] +
            " · #" +
            c.id,
      () => { close(); review(h, c); },
      pending ? "primary" : "",
    );
  }
  function shared() {
    const panel = group("rs-inbox");
    const mine = inbox === "sent";
    const items = data.handoffs.filter((h) => h.mine === mine)
      .sort((a, b) => Number(a.ready === false) - Number(b.ready === false));
    if (!items.length) {
      panel.append(el("p", mine ? "No sent tasks yet." : "No tasks have been shared with you yet.", "rs-notice"));
      return panel;
    }
    panel.append(tag(mine ? "Sent by you" : "Shared with me"));
    for (const h of items) {
      const cp = h.checkpoint;
      const item = group(
        "surface rs-card",
        group("row", el("h2", h.title), el("small", date(h.created_at))),
        el(
          "small",
          h.owner +
            " → " +
            (h.assignee || "Entire project") +
            " · Handoff #" + h.id + " · Checkpoint #" +
            cp.id,
        ),
        el("p", cp.criteria || cp.markdown.slice(0, 280), "rs-plain"),
      );
      const actions = group(
        "actions",
        button("View checkpoint", () => inspect(cp, h), "", "book"),
      );
      if (h.mine) item.append(progress(h));
      else if (h.dependencies?.length) item.append(acceptanceGate(h));
      if (h.mine)
        actions.append(
          button("Original session", () => visit({ id: cp.session_id })),
        );
      actions.append(continueButton(h));
      item.append(actions);
      if (!h.mine && h.branches.length)
        item.append(
          el(
            "small",
            "Started by " + h.branches.map((b) => b.name).join(", "),
          ),
        );
      for (const c of [...h.contributions].reverse())
        item.append(
          group(
            "row rs-notice",
            el("strong", c.author + " · #" + c.id),
            el("span", c.summary.slice(0, 220)),
            contributionButton(h, c),
          ),
        );
      panel.append(item);
    }
    return panel;
  }
  function sidebar(s) {
    const right = group("rs-side");
    if (s.parent) {
      const h = data.handoffs.find((x) => x.id === s.parent.handoff_id);
      const parent = group(
        "surface rs-block",
        tag("Branched from"),
        el("strong", s.parent.title),
      );
      if (h) {
        const c = h.contributions.filter((x) => x.session_id === s.id).at(-1);
        parent.append(
          button("View checkpoint", () => inspect(h.checkpoint, h), "", "book"),
        );
        if (c) {
          parent.append(contributionButton(h, c));
          if (c.note) parent.append(el("p", c.note, "rs-notice"));
        }
        if (!c || c.status === "revise") {
          if (!h.mine) {
            const update = h.progress?.[0];
            if (update?.note) parent.append(el("p", update.note, "rs-plain"));
            parent.append(button("Share progress", () => shareUpdate(h)));
          }
          const send = button(
            "Submit contribution",
            () => contribution(s, h),
            "primary",
          );
          send.disabled = busy(s);
          parent.append(send);
        }
      }
      right.append(parent);
    }
    const add = button("Add file", () => editFile(s), "", "plus");
    add.disabled = busy(s);
    const files = group(
      "surface rs-block",
      group("row", el("h3", "Files · " + s.files.length), add),
    );
    if (!s.files.length)
      files.append(
        el("small", "Add text, LaTeX, source code or CSV data for your agent."),
      );
    for (const f of s.files) {
      const b = button(f.name, () => editFile(s, f), "rs-item", "note");
      b.title = fileSize(f);
      files.append(b);
    }
    right.append(files, sessionExperiments(s, { dialog, download, busy }));
    const list = data.checkpoints.filter((c) => c.session_id === s.id);
    const cpPanel = group(
      "surface rs-block",
      el("h3", "Checkpoints · " + list.length),
    );
    if (!list.length)
      cpPanel.append(
        el(
          "small",
          "Use Delegate to save a private checkpoint or share selected evidence.",
        ),
      );
    for (const cp of list) {
      const b = button("", () => inspect(cp), "rs-item", "book");
      b.append(
        group(
          "",
          el("strong", cp.title),
          el("small", "#" + cp.id + " · " + date(cp.created_at)),
        ),
      );
      cpPanel.append(b);
    }
    right.append(cpPanel);
    const sent = data.handoffs.filter(
      (h) => h.mine && h.checkpoint.session_id === s.id,
    );
    if (sent.length) {
      const work = group(
        "surface rs-block",
        el("h3", "Delegated · " + sent.length),
      );
      for (const h of sent) {
        work.append(
          button(h.title, () => inspect(h.checkpoint, h), "rs-item", "graph"),
          progress(h),
        );
        for (const c of [...h.contributions].reverse())
          work.append(contributionButton(h, c));
      }
      right.prepend(work);
    }
    return right;
  }
  function composer(s) {
    const form = el("form", null, "rs-compose");
    const prompt = el("textarea");
    prompt.required = true;
    prompt.rows = 3;
    prompt.name = "text";
    prompt.maxLength = 64000;
    prompt.placeholder = s.messages.length
      ? "Ask a follow-up or change direction…"
      : "What would you like to investigate?";
    prompt.setAttribute("aria-label", "Message your agent");
    prompt.value = drafts.get(s.id) || "";
    prompt.oninput = () => drafts.set(s.id, prompt.value);
    const send = submit("Send", "primary");
    const error = el("p", null, "error");
    prompt.onkeydown = (e) => {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
        e.preventDefault();
        form.requestSubmit(send);
      }
    };
    form.append(
      prompt,
      error,
      group(
        "row",
        el(
          "small",
          (s.mode === "autonomous"
            ? "Up to " + s.turn_limit + " turns"
            : "One turn") + " · Includes all workspace files",
        ),
        send,
      ),
    );
    form.onsubmit = async (e) => {
      e.preventDefault();
      if (send.disabled || !prompt.value.trim()) return;
      send.disabled = true;
      prompt.readOnly = true;
      try {
        await api("sessions/" + s.id + "/send", { text: prompt.value });
        drafts.delete(s.id);
        prompt.value = "";
        await refresh(true);
      } catch (err) {
        error.textContent = err.message;
      } finally {
        send.disabled = false;
        prompt.readOnly = false;
      }
    };
    return form;
  }
  function session(s) {
    const agent = desktopLaunch.control(s);
    const needsAgent = !s.connected && s.status === "queued";
    if (needsAgent) agent.classList.add("primary");
    const loop = sessionLoop(s, { dialog, field, download, busy });
    const head = group(
      "rs-heading",
      group(
        "row",
        el("h2", s.title),
        group(
          "actions",
          agent,
          loop.control,
          researchPlanAction(s, {
            dialog, field, delegate: m => fromHistory(s, m, undefined, true),
          }),
          button("Delegate", () => delegate(s), needsAgent ? "" : "primary", "graph"),
        ),
      ),
      group(
        "rs-connection",
        icon("worker"),
        el("strong", nameOf(s)),
        el("span", s.model + " · " + s.mode),
        el(
          "span",
          s.connected ? "Connected" : "Disconnected",
          "badge " + (s.connected ? "accepted" : ""),
        ),
      ),
    );
    const thread = group("rs-thread");
    thread.setAttribute("role", "log");
    thread.setAttribute("aria-label", "Session history");
    if (!s.messages.length && !s.loop)
      thread.append(
        group(
          "rs-notice",
          el(
            "strong",
            s.parent
              ? "Continue from the checkpoint"
              : studio() ? "Your research session" : "A private research session",
          ),
          el(
            "span",
            s.parent
              ? "Review research.md in Files before sending your first message."
              : "Add files or send a question. When you delegate, you decide which messages and files to share.",
          ),
        ),
      );
    if (!s.connected && !busy(s))
      thread.append(el("small", desktopLaunch.intro()));
    function appendTurn(m, controls = null) {
      const entry = el(
        "article",
        null,
        "rs-turn rs-" + (m.role === "user" ? "user" : "agent"),
      );
      const header = el("header");
      if (m.role === "assistant") header.append(icon("worker"));
      header.append(
        el(
          "strong",
          m.imported_from
            ? (m.role === "user" ? "You" : titleOf[m.imported_from]) + " · imported"
            : m.role === "user"
            ? "You"
            : m.role === "assistant"
              ? nameOf(s)
              : "Research OS",
        ),
      );
      if (controls) {
        entry.setAttribute("aria-busy", "true");
        header.append(...controls);
      } else if (!m.imported_from) header.append(el("time", date(m.at)));
      entry.append(
        header,
        m.role === "assistant" ? readableReply(m.text) : text(m.text),
      );
      if (!controls && ["assistant", "user"].includes(m.role)) {
        const content = entry.lastElementChild;
        const selected = () => {
          const range = window.getSelection();
          return range && content.contains(range.anchorNode) && content.contains(range.focusNode)
            ? range.toString().trim() : "";
        };
        let excerpt = "";
        const link = button("Delegate from here", (event) => {
          fromHistory(s, m, selected() || (event.detail ? excerpt : ""));
          excerpt = "";
        }, "rs-delegate", "graph");
        link.onpointerdown = () => { excerpt = selected(); };
        if (studio() && m.role === "assistant" && !m.imported_from && !m.report_for)
          entry.append(group("actions studio-turn-actions", link, studio().dashboardAction(s, m)));
        else entry.append(link);
      }
      thread.append(entry);
    }
    for (const message of s.messages) appendTurn(message);
    async function change(action) {
      try {
        await api("sessions/" + s.id + "/" + action, {});
        await refresh(true);
      } catch (err) {
        toast(err.message);
      }
    }
    if (busy(s) && !s.loop?.active) {
      const state =
        s.status === "running"
          ? "Working"
          : s.connected
            ? "Queued"
            : desktopLaunch.waiting(s);
      const stop = button("Stop", () => change("stop"));
      if (s.partial) {
        appendTurn({ role: "assistant", text: s.partial }, [
          el("small", state),
          stop,
        ]);
      } else thread.append(group("row rs-notice", el("strong", state), stop));
    }
    if (["failed", "stopped"].includes(s.status))
      thread.append(
        group(
          "row rs-notice",
          el("span", s.error || "Stopped"),
          button("Retry", () => change("retry")),
        ),
      );
    const consolePanel = group("surface rs-console", head);
    if (loop.report) {
      const previous = host.querySelector(".report-view");
      consolePanel.append(
        reportWorkspace(s, thread, download, loop.report, previous),
      );
    } else if (loop.panel) consolePanel.append(loop.panel);
    consolePanel.append(thread);
    if (!busy(s)) consolePanel.append(composer(s));
    const layout = group("rs-layout", consolePanel, sidebar(s));
    layout.dataset.session = s.id;
    return layout;
  }
  function welcome({ create, bring, sharedButton, pending, downloadMac }) {
    const sample = [10, 12, 11, 13, 12, 42, 11, 13, 12];
    const chart = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    chart.setAttribute("viewBox", "0 0 288 80");
    chart.setAttribute("role", "img");
    chart.setAttribute("aria-label", "Sample response times in milliseconds: " + sample.join(", "));
    const draw = (tag, attrs) => {
      const node = document.createElementNS(chart.namespaceURI, tag);
      for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
      chart.append(node);
      return node;
    };
    for (const y of [12, 42, 72])
      draw("path", { d: "M0 " + y + "h288", stroke: "#bfdbd1", "stroke-dasharray": "3 4" });
    const points = sample.map((v, i) => [8 + 34 * i, 72 - v * 1.4]);
    const line = "M" + points.map(p => p.join(",")).join("L");
    draw("path", { d: line + "V72H8Z", fill: "#c6e7d9", opacity: 0.65 });
    draw("path", { d: line, stroke: "currentColor", "stroke-width": 2, fill: "none" });
    for (const [cx, cy] of points)
      draw("circle", { cx, cy, r: 3.5, fill: "#fff", stroke: "currentColor", "stroke-width": 2 });
    draw("text", { x: 190, y: 18, fill: "currentColor", "font-size": 12, "font-weight": 600 }).textContent = "42 ms";
    const example = button("Try this question", () => start(null, null,
      "How sensitive are response times to an outlier?",
      "Here are nine response times in milliseconds: " + sample.join(", ") +
      ". Compare the mean and median with and without the 42 ms observation. Show your calculations, explain whether excluding it is justified, and propose a follow-up test."
    ));
    example.dataset.rsAction = "example";
    const rehearse = button("Practice a handoff", () => {
      const times = sample.join(", ") + " ms.";
      const plan = { id: 1, role: "assistant", text: [
        "## Task 1 — Measure the outlier’s effect",
        "Compare the mean and median with and without the 42 ms observation. Sample: " + times,
        "**Success criteria:** Report all four values and explain whether excluding the observation is justified.",
        "## Task 2 — Check the conclusion",
        "Recalculate from the original sample and assess the recommendation. Sample: " + times,
        "**Success criteria:** Compare all four results to within 0.01 ms and explain any disagreement.",
      ].join("\n\n") };
      delegateConversation({owner: 0, messages: [plan]}, plan, null,
        [{id: 1, name: "Sample analyst"}, {id: 2, name: "Sample reviewer"}],
        {dialog, field, practice: true});
    });
    rehearse.dataset.rsAction = "practice";
    if (studio()) return studio().welcome({
      create, bring, sharedButton, pending, example, rehearse,
    });
    const intro = group(
      "rs-intro",
      el("h2", "What would you like to investigate?"),
      el("p", "Start with a question or bring selected messages from Codex or Claude Code. You choose what to share with your lab."),
      group("actions", create, bring),
    );
    const collaboration = group(
      "rs-invitation",
      group("rs-symbol", icon("note", 21)),
      group("rs-guide-text",
        el("h3", pending ? (pending === 1 ? "One task needs your attention" : pending + " tasks need your attention") : "Working with a collaborator?"),
        el("p", pending ? "Review the brief and continue in your own session." : "Open a task someone shared with you and pick up where they left off.")),
      sharedButton,
    );
    const setup = group(
      "rs-invitation",
      group("rs-symbol", icon("worker", 21)),
      group("rs-guide-text",
        el("h3", "Run an agent on your computer"),
        el("p", macBrowser
          ? "After creating a session, choose Connect agent. Your question waits until you connect a signed-in agent."
          : "Choose Start on this Mac and approve the connection. Your local Codex or Claude Code account handles requests.")),
    );
    if (downloadMac) setup.append(downloadMac);
    setup.append(capacity.settingsButton());
    const main = group("surface rs-welcome",
      group("rs-start", intro, group("rs-example",
        el("small", "SAMPLE DATA · 9 REQUESTS"),
        chart,
        el("h3", "How much does one slow request affect the average?"),
        group("actions", example, rehearse),
      )),
      ...(pending ? [setup] : [collaboration, setup]),
    );
    if (!pending) return main;
    collaboration.classList.add("surface", "rs-priority");
    return group("rs-welcome-stack", collaboration, main);
  }
  function paint() {
    const previousAction = host.querySelector("[data-rs-action]:focus")?.dataset.rsAction;
    const old = host.querySelector(".rs-layout");
    const prior = old?.querySelector(".rs-thread");
    const position =
      prior && prior.scrollHeight - prior.scrollTop - prior.clientHeight > 60
        ? prior.scrollTop
        : null;
    const focus = old?.querySelector(".rs-compose textarea");
    const keepFocus = focus && document.activeElement === focus;
    const s = data.sessions.find((x) => x.id === currentId) || data.sessions[0];
    currentId = s?.id || 0;
    const toolbar = group("rs-toolbar");
    const picker = el("select");
    picker.setAttribute("aria-label", "My sessions");
    if (inbox || !s) picker.add(new Option("My sessions", ""));
    for (const item of data.sessions)
      picker.add(new Option(item.title + " · #" + item.id, item.id));
    picker.value = inbox ? "" : String(currentId);
    picker.disabled = !s;
    picker.onchange = () => {
      if (picker.value) {
        selectSession(picker.value);
        paint();
      }
    };
    const sharedButton = button(
      "Shared with me",
      () => {
        inbox = inbox === "received" ? false : "received";
        paint();
      },
      "",
      "note",
    );
    const pending = data.handoffs.filter((h) =>
      !h.mine && h.ready !== false && (!h.contributions.length || h.contributions.at(-1).status === "revise"),
    ).length;
    if (pending) {
      const counter = el("span", String(pending), "rs-count");
      counter.setAttribute("aria-hidden", "true");
      sharedButton.title = pending === 1 ? "One shared task needs attention" : pending + " shared tasks need attention";
      sharedButton.append(counter);
    }
    sharedButton.setAttribute("aria-pressed", String(inbox === "received"));
    const sentButton = button("Sent by you", () => {
      inbox = inbox === "sent" ? false : "sent";
      paint();
    });
    sentButton.setAttribute("aria-pressed", String(inbox === "sent"));
    const reviews = data.handoffs.filter((h) =>
      h.mine && h.contributions.some((c) => c.status === "review")).length;
    if (reviews) {
      const counter = el("span", String(reviews), "rs-count");
      counter.setAttribute("aria-hidden", "true");
      sentButton.title = reviews + " tasks ready for review";
      sentButton.append(counter);
    }
    const create = button("New research", () => start(), "primary", "plus");
    const bring = button("Import session", () =>
      chooseSessionLog(dialog, (log, title, question) => start(null, log, title, question)));
    const downloadMac = macBrowser && token && actor.mac_preview
      ? button(null, macGuide, "rs-mac", "download") : null;
    if (downloadMac) {
      downloadMac.append(el("span", "Download for Mac"));
      downloadMac.setAttribute("aria-label", "Download for Mac");
      downloadMac.title = "Download for Mac";
    }
    for (const [key, control] of Object.entries({
      create, bring, sharedButton, sentButton, downloadMac, picker,
    })) if (control) control.dataset.rsAction = key;
    const root = group("rs-workspace");
    if (!inbox && !s) {
      root.append(welcome({ create, bring, sharedButton, pending, downloadMac }));
    } else {
      toolbar.append(
        s ? picker : button("Back to sessions", () => { inbox = false; paint(); }),
        group("actions rs-folders", sharedButton, sentButton),
        group("actions rs-tools", ...(studio() ? [studio().settings(dialog)] : []),
          capacity.settingsButton(), ...(downloadMac ? [downloadMac] : []), bring, create),
      );
      root.append(toolbar);
      if (inbox) root.append(shared());
      else {
        const sent = data.handoffs.filter(h => h.mine && h.checkpoint.session_id === s.id);
        if (sent.length) {
          const graph = executionGraph(s, sent, h => inspect(h.checkpoint, h));
          const previous = host.querySelector(".rs-execution");
          if (previous?.dataset.session === String(s.id)) graph.open = previous.open;
          root.append(graph);
          const synthesis = typeof synthesisPanel === "function" && synthesisPanel(s, sent);
          if (synthesis) root.append(synthesis);
        }
        root.append(session(s));
      }
    }
    const graphScroll = Number(old?.dataset.session) === currentId
      ? host.querySelector(".rs-map-scroll") : null;
    const offset = [graphScroll?.scrollLeft || 0, graphScroll?.scrollTop || 0];
    host.replaceChildren(root);
    root.querySelector(".rs-map-scroll")?.scrollTo(...offset);
    if (previousAction) {
      const control = root.querySelector('[data-rs-action="' + previousAction + '"]');
      control?.focus({ preventScroll: true });
    }
    const next = root.querySelector(".rs-thread");
    if (next) {
      const same = Number(old?.dataset.session) === currentId;
      next.scrollTop = same && position !== null ? position : next.scrollHeight;
      if (same && keepFocus) {
        const t = root.querySelector(".rs-compose textarea");
        t?.focus({ preventScroll: true });
        t?.setSelectionRange(focus.selectionStart, focus.selectionEnd);
      }
    }
  }
  function render(area, payload) {
    if (!area.querySelector(".rs-workspace")) {
      currentId =
        Number(new URL(location.href).searchParams.get("session")) || 0;
      inbox = false;
    }
    host = area;
    data = payload;
    for (const box of document.querySelectorAll(".rs-dialog[open] .rs-progress[data-id]")) {
      const h = data.handoffs.find((item) => item.mine && item.id === Number(box.dataset.id));
      if (h) box.replaceWith(progress(h));
    }
    for (const gate of document.querySelectorAll(".rs-dialog[open] .rs-gate[data-id]")) {
      const h = data.handoffs.find((item) => !item.mine && item.id === Number(gate.dataset.id));
      if (h && gate.classList.contains("rs-wait")) gate.replaceWith(acceptanceGate(h));
    }
    for (const blocked of document.querySelectorAll(".rs-dialog[open] [data-waiting]")) {
      const h = data.handoffs.find(item => item.id === Number(blocked.dataset.waiting));
      const dialog = blocked.closest("dialog");
      if (h?.ready) blocked.replaceWith(continueButton(h, () => dialog.close()));
    }
    paint();
  }
  return { render };
})();
