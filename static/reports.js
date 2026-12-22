"use strict";

// No model call or synthetic finding. Prefer a labeled answer in older one-paragraph
// reports. Keep the exact agent text available even when the excerpt is shortened.
function reportParts(source) {
  const body = source.trim();
  const chunks = body.split(/^#{1,4}\s+(Evidence|Limitations)\s*$/im);
  const sections = {};
  for (let i = 1; i < chunks.length; i += 2)
    sections[chunks[i].toLowerCase()] = chunks[i + 1].trim();
  const first = chunks[0].trim() || body;
  const answer = first.match(
    /(?:^|[.!?]\s+|\n)(?:\*\*)?(?:final answer|answer|conclusion|finding|result):(?:\*\*)?\s+([^\n]+)/i,
  );
  const line = (answer?.[1] || first).split(/\n\s*\n/)[0];
  const lead =
    line.length > 280 || answer
      ? line.split(/(?<=[.!?。])\s+(?=[A-Z0-9*#])/u)[0]
      : line;
  const excerpt = (text, limit) =>
    text.length <= limit
      ? text
      : text.slice(0, limit).replace(/\s+\S*$/, "") + "…";
  return {
    answer: excerpt(lead, 320),
    evidence: excerpt(sections.evidence || "", 640),
    limits: excerpt(
      sections.limitations ||
        first.match(/(?:^|[.!?]\s+|\n)Limitations?:\s+([^\n]+)/i)?.[1] ||
        "",
      500,
    ),
  };
}

function reportDisclosure(label, ...contents) {
  const box = el("details", null, "report-disclosure");
  box.append(el("summary", label), ...contents);
  return box;
}

function readableReply(source) {
  const original = renderResearchText(source);
  if (source.length < 900 || source.split("\n").length > 4) return original;
  const lead = reportParts(source).answer;
  return group(
    "report-reply",
    renderResearchText(lead),
    reportDisclosure("Full response", original),
  );
}

function reportWorkspace(session, thread, download, inspect, previous) {
  const loop = session.loop;
  const results = loop.history.filter((item) => item.kind === "result");
  const parts = reportParts(loop.reason);
  const duration = Math.max(0, Math.round(loop.ended_at - loop.started_at));
  const usage = [
    loop.runs + " / " + loop.max_runs + " runs",
    loop.calls + " / " + loop.max_calls + " calls",
    duration + " s elapsed",
  ];
  // Escape untrusted text in portable Markdown, including links, images and HTML.
  const safe = (s) =>
    String(s).replace(
      /[&<>\\[\]`*#_~!|]/g,
      (c) => "&#" + c.charCodeAt(0) + ";",
    );
  function exportReport() {
    const lines = [
      "# " + safe(session.title),
      "Agent report · " + safe(loop.model) + " · For review",
      "## Finding",
      safe(parts.answer),
      ...(parts.evidence ? ["## Evidence", safe(parts.evidence)] : []),
      ...(parts.limits ? ["## Limitations", safe(parts.limits)] : []),
      "## Research goal",
      safe(loop.goal),
      "## Success criteria",
      safe(loop.criteria),
      "## Experiment records",
    ];
    if (!results.length) lines.push("No experiment results were recorded.");
    for (const r of results) {
      lines.push("### Run " + r.run_id, safe(r.text));
      if (r.stdout_excerpt)
        lines.push("Output excerpt", safe(r.stdout_excerpt));
      if (r.stderr_excerpt) lines.push("Error excerpt", safe(r.stderr_excerpt));
      if (r.script_sha256)
        lines.push("Script SHA-256 — " + safe(r.script_sha256));
      for (const [file, hash] of Object.entries(r.output_sha256 || {}))
        lines.push(safe(file) + " · SHA-256 — " + safe(hash));
    }
    lines.push(
      "## Execution details",
      usage.join(" · "),
      "Time limit " +
        loop.max_seconds +
        " s · " +
        new Date(loop.started_at * 1000).toISOString(),
      "Session " +
        session.id +
        " · Loop " +
        loop.id +
        " · " +
        safe(loop.harness),
    );
    for (const [file, hash] of Object.entries(loop.input_sha256 || {}))
      lines.push("Input " + safe(file) + " · SHA-256 — " + safe(hash));
    if (loop.image_digest) lines.push("Image " + safe(loop.image_digest));
    const fence = "\u0060".repeat(
      Math.max(
        3,
        ...(loop.reason.match(/\u0060+/g) || []).map((s) => s.length + 1),
      ),
    );
    lines.push(
      "## Original agent response",
      fence + "text\n" + loop.reason + "\n" + fence,
    );
    download(
      "research-" + session.id + "-loop-" + loop.id + ".md",
      lines.join("\n\n") + "\n",
    );
  }
  const root = group("report-view");
  const key = session.id + "-" + loop.id;
  root.dataset.report = key;
  const same = previous?.dataset.report === key;
  const article = el("article", null, "report-content");
  article.setAttribute("aria-label", "Research report");
  const lead = group(
    "report-lead",
    group(
      "row",
      el("strong", "Agent finding", "report-label"),
      el("small", "For review · " + loop.model),
    ),
    renderResearchText(parts.answer),
  );
  article.append(lead);
  if (parts.evidence) article.append(renderResearchText(parts.evidence));
  const records = group("report-records");
  if (results.length) {
    records.append(el("h3", "Experiment evidence"));
    for (const item of results) {
      const run = session.experiments.find((r) => r.id === item.run_id);
      const status = item.exit_code ?? run?.exit_code;
      const target = button("Open run #" + item.run_id, () => {
        const control = root
          .closest(".rs-layout")
          ?.querySelector('[data-experiment="' + item.run_id + '"]');
        if (control) control.click();
        else toast("Reload the workspace to open this record.");
      });
      const label =
        status === 0
          ? "Completed"
          : status == null
            ? "View details"
            : "Failed · exit " + status;
      const files = Object.keys(item.output_sha256 || {});
      const row = group(
        "report-record",
        group(
          "row",
          target,
          el("small", label, status === 0 ? "" : "report-alert"),
        ),
      );
      const output = (
        status ? item.stderr_excerpt : item.stdout_excerpt
      )?.trim();
      if (output) {
        const lines = output.split("\n");
        const excerpt = lines.slice(-2).join("\n");
        if (lines.length > 2) row.append(el("small", "Output excerpt"));
        row.append(
          el(
            "pre",
            excerpt.length > 200 ? excerpt.slice(0, 200) + "…" : excerpt,
          ),
        );
      } else row.append(el("p", item.text));
      if (files.length)
        row.append(el("small", files.join(" · "), "report-files"));
      if (item === results.at(-1) && !["running", "queued"].includes(session.status)) showReportData(session, item, row);
      records.append(row);
    }
  } else
    records.append(
      el(
        "p",
        "The agent submitted a report without running an experiment.",
        "rs-notice",
      ),
    );
  article.append(records);
  if (parts.limits)
    article.append(
      group(
        "report-limits",
        el("strong", "Limitations"),
        renderResearchText(parts.limits),
      ),
    );

  const technical = reportDisclosure(
    "Scope and execution details",
    el("strong", "Research goal"),
    el("p", loop.goal),
    el("strong", "Success criteria"),
    el("p", loop.criteria),
    el("strong", "Approved files"),
    el("p", loop.files.join(", ") || "None"),
    el(
      "small",
      "Approved " +
        date(loop.started_at * 1000) +
        " · Time limit " +
        loop.max_seconds +
        " s",
    ),
    el("small", loop.image_digest),
  );
  const original = reportDisclosure(
    "Full agent response",
    renderResearchText(loop.reason),
  );
  article.append(technical, original);
  if (same)
    [technical, original].forEach((box, i) => {
      box.open = !!previous.querySelectorAll(".report-disclosure")[i]?.open;
    });
  const report = button("Report", () => select(true));
  const conversation = button("Conversation", () => select(false));
  const toolbar = group(
    "row report-nav",
    group("actions", report, conversation),
    group(
      "actions",
      button("View history", inspect),
      button("Download Markdown", exportReport, "", "download"),
    ),
  );
  const stats = group(
    "loop-panel report-stats",
    group("loop-usage", ...usage.map((t) => el("span", t))),
  );
  root.append(toolbar, article);
  article.append(stats);
  function select(show) {
    article.hidden = !show;
    thread.hidden = show;
    report.setAttribute("aria-pressed", String(show));
    conversation.setAttribute("aria-pressed", String(!show));
    root.dataset.view = show ? "report" : "conversation";
    if (!show && thread.isConnected) thread.scrollTop = thread.scrollHeight;
  }
  const last = session.messages.at(-1);
  select(
    !["running", "queued", "stopped", "failed"].includes(session.status) &&
      (same && previous.dataset.count === String(session.messages.length)
        ? previous.dataset.view === "report"
        : last?.loop_id === loop.id || last?.text === loop.reason),
  );
  root.dataset.count = String(session.messages.length);
  return root;
}

// Plot small, unambiguous CSVs only. Retain exact text and the full run link.
async function showReportData(session, item, container) {
  const name = Object.keys(item.output_sha256 || {}).find((n) =>
    /\.csv$/i.test(n),
  );
  if (!name || item.exit_code !== 0) return;
  try {
    const run = await api(
      "sessions/" + session.id + "/experiment/" + item.run_id,
    );
    const file = run.result?.files.find(
      (f) => f.name === name && f.sha256 === item.output_sha256[name],
    );
    if (!file || file.content.includes('"')) return;
    const [headers, ...rows] = file.content
      .trim()
      .split(/\r?\n/)
      .map((line) => line.split(",").map((v) => v.trim()));
    if (
      headers.length < 2 ||
      headers.length > 5 ||
      !headers.every((h) => h.length > 0 && h.length <= 32) ||
      rows.length < 2 ||
      rows.length > 8 ||
      !rows.every(
        (r) => r.length === headers.length && r.every((v) => v.length <= 36),
      )
    )
      return;
    const values = rows.map((r) => Number(r[1]));
    if (
      !rows.every(
        (r) =>
          r[0] && r[1] && /^\+?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(r[1]),
      ) ||
      !values.every(Number.isFinite) ||
      Math.max(...values) <= 0
    )
      return;
    const table = el("table", null, "report-table");
    table.append(
      el("caption", name + " · " + headers[1] + " by " + headers[0]),
    );
    const head = el("tr");
    for (const h of headers) head.append(el("th", h));
    table.append(head);
    for (let i = 0; i < rows.length; i++) {
      const tr = el("tr");
      rows[i].forEach((value, index) => {
        const cell = el("td", value);
        if (index === 1) {
          const bar = el("meter");
          bar.setAttribute("aria-hidden", "true");
          bar.min = 0;
          bar.max = Math.max(...values);
          bar.value = values[i];
          cell.append(bar);
        }
        tr.append(cell);
      });
      table.append(tr);
    }
    container.append(group("report-table-wrap", table));
  } catch {
    // Chart previews are optional. The original run remains available.
  }
}
