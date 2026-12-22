"use strict";

// A conversation can have several chat turns without permission to run any code.
// Both the local runner and the session owner explicitly authorize experiments.
function sessionLoop(session, { dialog, field, download, busy }) {
  const loop = session.loop;
  const path = "sessions/" + session.id + "/";
  const pair = () => connectSession(session, true);
  const pending = (session.experiments || []).some((r) =>
    ["queued", "running"].includes(r.status),
  );
  const setup = () =>
    group(
      "rs-notice",
      el("strong", "Waiting for an agent with experiment permission"),
      el(
        "span",
        "Select Docker and “Allow autonomous experiments” in the connection settings, then run the updated command.",
      ),
      button("Set up agent", pair, "", "cpu"),
    );
  function plan() {
    const { d, body, f, action } = dialog("Plan autonomous experiments");
    d.classList.add("loop-plan");
    const goal = field("goal", "Research goal", "textarea");
    const criteria = field("criteria", "Success criteria", "textarea");
    for (const element of [goal, criteria]) {
      element.lastChild.maxLength = 4000;
      element.lastChild.rows = 2;
    }
    goal.lastChild.placeholder = "What should the agent investigate?";
    criteria.lastChild.placeholder = "What evidence would answer the question?";
    const example = button("Use example", () => {
      goal.lastChild.value =
        "Test how the error of the midpoint rule changes when integrating x² from 0 to 1.";
      criteria.lastChild.value =
        "Run once with 10 intervals, then use the result to plan a second run with 20. Compare both errors against 1/3 and save CSV evidence.";
      for (const box of [goal.lastChild, criteria.lastChild]) {
        box.style.height = "auto";
        box.style.height = box.scrollHeight + 3 + "px";
      }
      approve.checked = false;
    });
    body.append(
      group("row", el("strong", session.model), example),
      goal,
      criteria,
    );
    const files = session.files.filter(
      (item) => !["experiment.py", "output"].includes(item.name.toLowerCase()),
    );
    if (files.length) {
      const picker = group("rs-picker");
      for (const item of files) {
        const input = el("input");
        input.type = "checkbox";
        input.name = "files";
        input.value = item.name;
        const label = el("label", null, "rs-check");
        label.append(input, el("span", item.name));
        picker.append(label);
      }
      body.append(
        group("loop-inputs", el("strong", "Input files · Optional"), picker),
      );
    }
    body.append(
      el(
        "small",
        "Your provider receives the goal, criteria, selected files and experiment results. Docker receives the script and selected files.",
      ),
    );
    function limit(key, label, initial, min, max) {
      const box = field(key, label, "number", initial);
      const input = box.lastChild;
      input.min = min;
      input.max = max;
      input.step = 1;
      input.inputMode = "numeric";
      box.append(el("small", min + "–" + max));
      return box;
    }
    const note = el("small");
    const budget = group(
      "loop-budget",
      el("strong", "Resource limits"),
      group(
        "loop-grid",
        limit("max_runs", "Runs", 2, 1, 8),
        limit("max_calls", "Model calls", 3, 2, 12),
        limit("max_seconds", "Seconds", 600, 30, 3600),
      ),
      note,
      el(
        "small",
        "The clock starts at approval, including time offline. Each Python run gets up to 20 seconds, 1 CPU and 256 MiB, with no external network. Model calls use your provider account.",
      ),
    );
    body.append(budget);
    if (!session.autonomy_connected) body.append(setup());
    const approve = el("input");
    approve.type = "checkbox";
    approve.required = true;
    const consent = el("label", null, "rs-check loop-consent");
    consent.append(
      approve,
      el(
        "span",
        "I approve the agent proposing and running scripts without further review within these limits.",
      ),
    );
    body.append(consent);
    function update() {
      const calls = f.elements.max_calls.valueAsNumber;
      const runs = f.elements.max_runs.valueAsNumber;
      note.textContent =
        calls <= runs
          ? "Allow one extra model call to inspect the last result. The agent may run fewer experiments than requested."
          : "Each proposal and final analysis uses a model call.";
    }
    f.oninput = (e) => {
      if (e.target !== approve) approve.checked = false;
      update();
    };
    update();
    action("Approve and start", async (v, form) => {
      await api(path + "loop-start", {
        goal: v.goal.trim(),
        criteria: v.criteria.trim(),
        files: form.getAll("files"),
        max_calls: Number(v.max_calls),
        max_runs: Number(v.max_runs),
        max_seconds: Number(v.max_seconds),
      });
      return () => refresh(true);
    });
    d.showModal();
  }
  const start = button("Plan experiments", plan, "", "goal");
  start.disabled = busy(session) || pending;
  if (start.disabled)
    start.title = "Finish the current turn or experiment first.";
  if (!loop) return { control: start };
  const describe = (loop) => {
    const states = {
      thinking: loop.runs ? "Inspecting results" : "Planning",
      experiment: "Running experiment",
      completed: "Completed",
      failed: "Failed",
      stopped: "Stopped",
      exhausted: "Budget exhausted",
    };
    return loop.active && !session.autonomy_connected
      ? "Waiting for agent"
      : states[loop.status] || loop.status;
  };
  const status = describe(loop);
  const labels = {
    approved: "Budget approved",
    call: "Model call",
    proposal: "Proposal",
    result: "Result",
    report: "Agent report",
    stopped: "Stopped",
    exhausted: "Budget exhausted",
    failed: "Failed",
  };
  function stats(loop) {
    const time = loop.active
      ? "Deadline " + new Date(loop.deadline * 1000).toLocaleTimeString()
      : "Limit " + loop.max_seconds + " s";
    return group(
      "loop-usage",
      el("span", loop.runs + " / " + loop.max_runs + " runs"),
      el("span", loop.calls + " / " + loop.max_calls + " calls"),
      el("span", time),
    );
  }
  async function inspect() {
    const { d, body, close, actions } = dialog("Experiment history");
    d.classList.add("loop-log");
    close.textContent = "Close";
    const picker = el("select");
    picker.setAttribute("aria-label", "Approved loops");
    body.append(el("small", "Loading history…"));
    d.showModal();
    let items;
    try {
      items = (await api(path + "loop-history")).loops;
      if (!d.open) return;
    } catch (err) {
      body.replaceChildren(el("p", err.message));
      return;
    }
    for (const item of items)
      picker.add(
        new Option(
          "#" +
            item.id +
            " · " +
            describe(item) +
            " · " +
            item.goal.slice(0, 80),
          item.id,
        ),
      );
    const detail = group("rs-body");
    body.replaceChildren(picker, detail);
    const selected = () => items[picker.selectedIndex];
    function render(loop) {
      const timeline = el("ol", null, "loop-steps");
      const summary = group(
        "loop-budget",
        group(
          "row",
          el("strong", describe(loop)),
          el("small", "Approved " + date(loop.started_at * 1000)),
        ),
        stats(loop),
        el(
          "small",
          (loop.ended_at
            ? "Elapsed " + Math.ceil(loop.ended_at - loop.started_at)
            : "Time limit " + loop.max_seconds) +
            " s · " +
            loop.model,
        ),
      );
      detail.replaceChildren(
        summary,
        group("loop-inputs", el("strong", "Goal"), el("p", loop.goal)),
        group(
          "loop-inputs",
          el("strong", "Success criteria"),
          el("p", loop.criteria),
        ),
        el("small", "Input files · " + (loop.files.join(", ") || "None")),
        timeline,
      );
      for (const event of loop.history) {
        const item = el("li");
        item.append(
          group(
            "row",
            el("strong", labels[event.kind] || event.kind),
            el("time", new Date(event.at * 1000).toLocaleTimeString()),
          ),
        );
        if (event.text && event.kind !== "approved")
          item.append(el("p", event.text));
        if (event.run_id && event.kind === "proposal") {
          item.append(
            button(
              "View run #" + event.run_id,
              () => {
                d.close();
                const target = document.querySelector(
                  '.rs-layout[data-session="' +
                    session.id +
                    '"] [data-experiment="' +
                    event.run_id +
                    '"]',
                );
                if (target) target.click();
                else toast("Open the session again to view the run.");
              },
              "",
              "note",
            ),
          );
        }
        timeline.append(item);
      }
    }
    picker.onchange = () => render(selected());
    render(selected());
    actions.prepend(
      button(
        "Download history",
        () =>
          download(
            "experiment-history-" + selected().id + ".json",
            JSON.stringify(selected(), null, 2),
          ),
        "",
        "download",
      ),
    );
  }
  if (loop.status === "completed") return { control: start, report: inspect };
  const stop = button(
    "Stop loop",
    async () => {
      stop.disabled = true;
      try {
        await api(path + "loop-stop", {});
        await refresh(true);
      } catch (e) {
        stop.disabled = false;
        toast(e.message);
      }
    },
    "danger",
  );
  const panel = group(
    "loop-panel",
    group(
      "row",
      group(
        "actions",
        icon("pulse"),
        el("strong", "Autonomous experiments"),
        el("span", status, "badge"),
      ),
      button("View history", inspect),
    ),
    stats(loop),
    el("p", loop.active ? loop.goal : loop.reason || loop.goal, "loop-summary"),
  );
  if (loop.active && !session.autonomy_connected) panel.append(setup());
  else if (loop.active && loop.history.length) {
    const latest = loop.history.at(-1);
    panel.append(
      el(
        "small",
        (labels[latest.kind] || latest.kind) + " · " + latest.text,
        "loop-summary",
      ),
    );
  }
  return { control: loop.active ? stop : start, panel };
}
