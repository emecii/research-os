"use strict";
const research = (() => {
  let objectives = [],
    workers = [],
    agentKeys = [],
    budget,
    policy,
    usage,
    currentId = Number(new URLSearchParams(location.search).get("objective")),
    signature = "";
  let pendingPayload, requestKey;
  const names = {
    planning: "Planning",
    executing: "Executing",
    verifying: "Verifying",
    completed: "Completed",
    blocked: "Blocked",
    stopped: "Stopped",
    supported: "Supported",
    disputed: "Disputed",
    inconclusive: "Inconclusive",
    online: "Online",
    busy: "Busy",
    offline: "Offline",
    enabled: "Enabled",
    paused: "Paused",
    capped: "Capped",
  };
  const initialView = () => {
    const v = new URLSearchParams(location.search).get("view");
    return isView(v) ? v : "all";
  };
  const extras = {
    sessions: "sessions",
    store: "harnesses",
    graph: "knowledge",
  };
  const isView = (v) =>
    ["sessions", "objectives", "workers", "graph", "store"].includes(v);
  const pages = new Map();
  const fetchData = (v) =>
    Object.hasOwn(extras, v)
      ? api(extras[v]).then((payload) => ({ page: v, payload }))
      : isView(v)
        ? Promise.all([
            api("objectives"),
            api("workers"),
            api("budget"),
            v === "workers" && lead() && actor.project !== "local"
              ? api("agent-keys")
              : [],
            v === "workers" ? api("workers/policy") : null,
            v === "workers" ? api("workers/usage") : null,
          ])
        : null;
  function update(data) {
    if (!data) return false;
    if (data.page) {
      const hash = JSON.stringify(data.payload);
      if (pages.get(data.page)?.hash === hash) return false;
      pages.set(data.page, { hash, payload: data.payload });
      return true;
    }
    // Heartbeats should not steal focus or collapse evidence in the objective inspector.
    data[1].sort((a, b) => a.id - b.id);
    const key = JSON.stringify(data, (k, v) =>
      k === "last_seen" && view === "objectives" ? undefined : v,
    );
    if (key === signature) return false;
    signature = key;
    [objectives, workers, budget, agentKeys, policy, usage] = data;
    if ($("#agent-dialog").open) agentPresence();
    if ($("#objective-dialog").open) modelOptions();
    return true;
  }
  function status(value) {
    const style =
      {
        supported: "accepted",
        online: "accepted",
        enabled: "accepted",
        inconclusive: "review",
        blocked: "review",
        paused: "review",
        capped: "review",
        disputed: "cancelled",
        busy: "running",
        executing: "running",
        verifying: "running",
        planning: "running",
      }[value] || "";
    return el("span", names[value] || value, "badge " + style);
  }
  const open = (o) => ["planning", "executing", "verifying"].includes(o.status);
  const available = () => workers.filter((w) => w.status !== "offline").length;
  function restriction(w) {
    if (w.paused) return "paused";
    if (w.daily_limit != null && w.daily_used >= w.daily_limit) return "capped";
    return "";
  }
  const liveJobs = (o) => o.active_jobs ?? (o.active ? [o.active] : []);
  const evidence = (o) => o.step_results?.length ? o.step_results : o.results;
  const prerequisites = (o, index) =>
    o.dependencies?.[index] ?? (o.parallel || !index ? [] : [index - 1]);
  const stepNumbers = (indices) => indices.map((i) => i + 1).join(", ");
  const idText = (o) => "OBJ-" + String(o.id).padStart(4, "0");
  const example = {
    objective:
      "Does the candidate reduce latency, and is the result robust to outliers?",
    context:
      "Baseline: 15, 16, 15, 15, 17, 16, 15, 16\nCandidate: 11, 13, 12, 10, 11, 12, 13, 52",
  };
  function expandable(id, title, ...children) {
    const d = el("details");
    d.dataset.key = id;
    d.append(el("summary", title), ...children);
    return d;
  }
  function stat(label, value, hint) {
    return group(
      "research-stat",
      el("span", label, "ref"),
      el("strong", value),
      el("p", hint, "muted"),
    );
  }
  function render(v) {
    const area = $("#research");
    if (Object.hasOwn(extras, v)) {
      const page = pages.get(v);
      if (!page) return area.replaceChildren(el("p", "Loading…", "empty"));
      if (v === "sessions") return researchSessions.render(area, page.payload);
      return (v === "store" ? harnessStore : knowledgeGraph).render(
        area,
        page.payload,
      );
    }
    const expanded = new Set(
      [...area.querySelectorAll("details[open]")].map((d) => d.dataset.key),
    );
    const scroll = area.querySelector(".objective-list")?.scrollTop || 0;
    if (!budget)
      return area.replaceChildren(el("p", "Loading project…", "empty"));
    area.replaceChildren(v === "workers" ? network() : workspace());
    for (const d of area.querySelectorAll("details"))
      d.open = expanded.has(d.dataset.key);
    const list = area.querySelector(".objective-list");
    if (list) list.scrollTop = scroll;
  }
  function workspace() {
    const go = button(
      available() + " connected",
      () => navigate("workers"),
      "text-btn",
      "cpu",
    );
    if (!objectives.length) {
      const actions = group("actions");
      if (lead())
        actions.append(
          button(
            "Try a sample objective",
            () => compose(true),
            "primary",
            "run",
          ),
        );
      actions.append(
        button("View workers", () => navigate("workers"), "", "cpu"),
      );
      return group(
        "surface first-goal",
        group("objective-icon", icon("goal", 30)),
        el("h2", "From question to evidence"),
        el(
          "p",
          lead()
            ? "Give the lab a question and the data to investigate it. Workers plan the analysis and run independent steps in parallel. A separate worker checks the results."
            : "The lab lead can start a new objective. Plans, evidence and verification reports will appear here.",
        ),
        actions,
      );
    }
    const current = objectives.find((o) => o.id === currentId) || objectives[0];
    currentId = current.id;
    const url = new URL(location.href);
    if (url.searchParams.get("objective") !== String(current.id)) {
      url.searchParams.set("objective", String(current.id));
      history.replaceState(null, "", url);
    }
    const list = group("objective-list");
    for (const o of objectives) {
      const row = button(
        "",
        () => {
          currentId = o.id;
          render("objectives");
          $("#objective-detail").focus({ preventScroll: true });
          if (matchMedia("(max-width:760px)").matches)
            $("#objective-detail").scrollIntoView();
        },
        "task",
      );
      row.setAttribute("aria-current", current.id === o.id);
      row.append(
        group("row", el("span", idText(o), "ref"), status(o.status)),
        el("strong", o.objective),
        group(
          "meta",
          metric(
            "cpu",
            o.verifier_model && o.verifier_model !== o.model
              ? o.model + " → " + o.verifier_model
              : o.model,
          ),
          el("span", o.used + " / " + o.budget + " calls"),
        ),
      );
      if (o.status === "executing") {
        const count = evidence(o).filter(Boolean).length;
        row.append(el("small", count + " of " + o.steps.length + " steps returned · " +
          liveJobs(o).length + " running", "dispatch-progress"));
      }
      list.append(row);
    }
    return group(
      "objective-layout",
      group(
        "queue surface",
        group(
          "row goal-head",
          el("span", objectives.length + " total", "ref"),
          go,
        ),
        list,
      ),
      detail(current),
    );
  }
  function detail(o) {
    const article = el("article", null, "surface stack");
    article.id = "objective-detail";
    article.tabIndex = -1;
    article.append(
      group("row", el("span", idText(o), "ref"), status(o.status)),
      el("h2", o.objective),
      group(
        "meta",
        metric(
          "cpu",
          o.verifier_model && o.verifier_model !== o.model
            ? o.model + " → " + o.verifier_model
            : o.model,
        ),
        metric("pulse", o.used + " of " + o.budget + " calls"),
        el("span", o.timeout + "s per call"),
        el("span", o.author),
        el("time", date(o.created_at)),
      ),
    );
    const provenance = group("actions");
    const related = (label, url) => {
      const a = el("a", label, "ref");
      a.href = url;
      provenance.append(a);
    };
    if (o.harness)
      related(
        o.harness.title +
          " v" +
          o.harness.version +
          " · " +
          (o.harness.cpu_cores ?? 1) +
          " CPU · " +
          (o.harness.memory_mib ?? 256) +
          " MiB",
        "?view=store&harness=" + o.harness.id,
      );
    related("Explore evidence ↗", "?view=graph&node=objective:" + o.id);
    article.append(provenance);
    const results = evidence(o);
    const completed = results.filter(Boolean).length;
    const jobs = liveJobs(o);
    const stages = group("stage-strip");
    for (const [i, label] of ["Plan", "Execute", "Verify"].entries()) {
      const done = [
        o.steps.length,
        completed && completed === o.steps.length,
        o.verification,
      ][i];
      const now = o.status === ["planning", "executing", "verifying"][i];
      const value =
        i === 1 && o.steps.length
          ? " · " + completed + "/" + o.steps.length
          : "";
      stages.append(
        group(
          done ? "done" : now ? "now" : "",
          done ? icon("check", 15) : el("span", i + 1),
          el("strong", label + value),
        ),
      );
    }
    article.append(stages);
    if (o.verification) {
      const v = o.verification;
      const verifier = o.attempts?.find(
        (a) => a.stage === "verify" && a.outcome === "submitted",
      );
      article.append(
        group(
          "verdict " + (v.verdict === "supported" ? "positive" : "caution"),
          group("row", el("h3", "Independent verification"), status(v.verdict)),
          el("p", v.summary, "copy"),
          expandable(
            o.id + "-verification",
            "Verification evidence" + (verifier ? " · " + verifier.name : ""),
            el("p", v.evidence, "copy"),
          ),
        ),
      );
    }
    if (open(o) || o.reason) {
      const stage = {
        planning: "plan",
        executing: "execute",
        verifying: "verify",
      }[o.status];
      const target = stage === "verify" ? o.verifier_model || o.model : o.model;
      const eligible = workers.some(
        (w) =>
          w.status !== "offline" &&
          !restriction(w) &&
          (!w.restricted_to || w.restricted_to === o.id) &&
          w.model === target &&
          (!o.parallel || stage === "verify" || w.parallel_capable) &&
          (stage !== "verify" ||
            !o.attempts.some((a) => a.stage !== "verify" &&
              (a.worker_id === w.id || (w.actor_id && a.actor_id === w.actor_id)))) &&
          (w.cpu_cores ?? 1) >= (o.harness?.cpu_cores ?? 1) &&
          (w.memory_mib ?? 256) >= (o.harness?.memory_mib ?? 0) &&
          w.stages.includes(stage) &&
          (!o.literature_query || w.literature),
      );
      let hint =
        o.status === "verifying"
          ? "Waiting for an independent verifier."
          : "Waiting for a compatible worker.";
      if (!eligible)
        hint =
          "No connected " +
          target +
          " worker " +
          (o.literature_query ? "with Crossref access " : "") +
          "can run this stage.";
      if (!eligible && o.parallel && stage !== "verify")
        hint += " Connect an updated runner with " + stage + " access.";
      if (!eligible && stage === "verify")
        hint = "Waiting for an independent verifier. Connect a separate " +
          target + " worker that did not plan or execute this objective.";
      if (budget.running >= budget.concurrency)
        hint = "All project slots are in use.";
      if (budget.used >= budget.daily_limit)
        hint = "The daily call limit has been reached.";
      if (jobs.length)
        hint = jobs.length > 1
          ? jobs.length + " workers are running steps in parallel."
          : jobs[0].name + (stage === "verify"
            ? " is verifying the combined evidence."
            : stage === "plan" ? " is building the research plan."
            : " is working on this objective.");
      article.append(
        group(
          "row agent-state",
          el("p", o.reason || hint),
          button(
            "Worker network",
            () => navigate("workers"),
            "text-btn",
            "cpu",
          ),
        ),
      );
    }
    if (o.steps.length) {
      const plan = group(
        "research-plan",
        group("row plan-heading", el("h3", "Research plan"),
          el("small", o.parallel ? "Parallel dispatch" : "Sequential dispatch")),
      );
      for (const [i, step] of o.steps.entries()) {
        const result = results[i];
        const runner = jobs.find((j) => j.stage === "execute" &&
          (j.index ?? o.results.length) === i);
        const author = o.attempts.find((a) =>
          a.stage === "execute" && a.index === i && a.outcome === "submitted");
        const deps = prerequisites(o, i);
        const waiting = deps.filter((d) => !results[d]);
        const label = result ? "Returned" : runner ? "Running" :
          !open(o) ? "Unfinished" : waiting.length ? "Waiting" : "Ready";
        const heading = group(
          "step-heading",
          el("strong", step.title),
          el("span", label, "badge" + (result ? " accepted" :
            runner ? " running" : label === "Ready" ? " review" : "")),
        );
        const body = group("step-body", heading);
        const notes = [];
        if (runner || author) notes.push((runner || author).name);
        if (deps.length) {
          const links = waiting.length ? waiting : deps;
          notes.push((waiting.length && open(o) ? "Waiting for " : "Requires ") +
            (links.length === 1 ? "step " : "steps ") + stepNumbers(links));
        }
        if (notes.length) body.append(el("small", notes.join(" · "), "step-owner"));
        body.append(el("p", step.instruction, "muted"));
        if (result)
          body.append(
            el("p", result.summary, "copy"),
            expandable(
              o.id + "-e" + i,
              "View evidence",
              el("p", result.evidence, "copy"),
            ),
          );
        plan.append(
          group(
            "plan-step" + (runner ? " in-progress" : ""),
            group(
              result ? "step-point done" : "step-point",
              result ? icon("check", 15) : el("span", i + 1),
            ),
            body,
          ),
        );
      }
      article.append(plan);
    }
    if (o.literature_query)
      article.append(
        group(
          "",
          el("h3", "Crossref query"),
          el("p", o.literature_query, "copy"),
        ),
      );
    if (o.context)
      article.append(
        expandable(
          o.id + "-context",
          "Original context and data",
          el("p", o.context, "copy"),
        ),
      );
    if (o.attempts?.length) {
      const calls = group("calls");
      for (const a of o.attempts) {
        const label =
          a.stage === "execute"
            ? "Step " + (a.index + 1)
            : a.stage === "plan"
              ? "Plan"
              : "Verify";
        calls.append(
          group(
            "call",
            group(
              "",
              el("strong", label + " · " + a.name),
              el(
                "small",
                a.harness + " · " + a.model + " · Worker " + a.worker_id,
              ),
            ),
            group("", el("span", a.outcome), el("time", date(a.started_at))),
          ),
        );
      }
      article.append(
        expandable(
          o.id + "-calls",
          "Worker calls · " + o.attempts.length,
          calls,
        ),
      );
    }
    if (o.verification) {
      const actions = group("actions");
      actions.append(
        button(
          "Download report",
          () => {
            const lines = [
              idText(o),
              o.objective,
              o.created_at,
              "Independent assessment · " + o.verification.verdict,
              o.verification.summary,
              o.verification.evidence,
              "Original context",
              o.context,
              o.literature_query || "",
            ];
            if (o.harness)
              lines.push(
                "Harness · " + o.harness.slug + " v" + o.harness.version,
                "SHA-256 · " + o.harness.digest,
              );
            for (const ref of o.knowledge_sources || [])
              lines.push("Evidence snapshot · " + ref.id + " · " + ref.status);
            o.steps.forEach((s, i) =>
              lines.push(
                i + 1 + ". " + s.title,
                s.instruction,
                prerequisites(o, i).length
                  ? "Requires steps " + stepNumbers(prerequisites(o, i))
                  : "Independent step",
                results[i].summary,
                results[i].evidence,
              ),
            );
            lines.push(
              "Worker calls",
              ...o.attempts.map((a) =>
                [a.started_at, a.stage === "execute" ? "Step " + (a.index + 1) : a.stage,
                  a.name, a.model, a.outcome].join(" · "),
              ),
            );
            const a = document.createElement("a");
            a.href = URL.createObjectURL(
              new Blob([lines.join("\n\n")], {
                type: "text/plain;charset=utf-8",
              }),
            );
            a.download = idText(o) + "-report.txt";
            a.click();
            setTimeout(() => URL.revokeObjectURL(a.href), 15000);
          },
          "",
          "download",
        ),
      );
      article.append(actions);
    }
    const timeline = el("ol", null, "timeline");
    for (const e of [...o.events].reverse()) {
      const li = el("li", e.message, "event");
      li.append(el("time", date(e.at)));
      timeline.append(li);
    }
    article.append(
      expandable(o.id + "-log", "Activity · " + o.events.length, timeline),
    );
    if (lead() && open(o))
      article.append(
        group(
          "actions",
          button(
            "Stop objective",
            () => {
              $("#stop-form").dataset.objective = o.id;
              $("#stop-form .error").textContent = "";
              $("#stop-dialog").showModal();
            },
            "text-btn",
          ),
        ),
      );
    return article;
  }
  function editContribution() {
    // Keep the draft outside the live roster, which refreshes on every heartbeat.
    const original = policy;
    const dialog = el("dialog");
    dialog.id = "contribution-dialog";
    dialog.setAttribute("aria-labelledby", "contribution-title");
    const form = el("form");
    const title = el("h2", "My contribution");
    title.id = "contribution-title";
    const mode = el("select");
    mode.name = "mode";
    mode.add(new Option("Accept new stages", "active"));
    mode.add(new Option("Pause new stages", "paused"));
    mode.value = policy.paused ? "paused" : "active";
    const modeLabel = el("label", "Objective workers");
    modeLabel.append(mode);
    const limit = el("input");
    Object.assign(limit, {
      type: "number",
      min: "1",
      max: "10000",
      name: "daily_limit",
      value: policy.daily_limit ?? "",
      placeholder: "Project limits only",
    });
    const limitLabel = el("label", "Daily stage starts (optional)");
    limitLabel.append(limit);
    const error = el("p", "", "error");
    error.setAttribute("role", "alert");
    const save = submit("Save changes", "primary");
    const cancel = button("Cancel", () => dialog.close());
    form.append(
      title,
      el("p", policyScope(), "muted"),
      modeLabel,
      limitLabel,
      el(
        "p",
        "Each retry counts as another start. Limits reset at midnight UTC. Running stages can finish.",
        "muted",
      ),
      error,
      group("actions", cancel, save),
    );
    form.onsubmit = async (e) => {
      e.preventDefault();
      if (save.disabled) return;
      if (
        policy?.paused !== original.paused ||
        policy?.daily_limit !== original.daily_limit
      ) {
        error.textContent =
          "Your settings changed elsewhere. Reopen this dialog to review them.";
        return;
      }
      save.disabled = cancel.disabled = true;
      try {
        await api("workers/policy", {
          expected: { paused: original.paused, daily_limit: original.daily_limit },
          paused: mode.value === "paused",
          daily_limit: limit.value === "" ? null : limit.valueAsNumber,
        });
        dialog.close();
        toast("Contribution settings saved");
        await refresh(true);
      } catch (err) {
        error.textContent = err.message;
      } finally {
        save.disabled = cancel.disabled = false;
      }
    };
    dialog.oncancel = (e) => {
      if (save.disabled) e.preventDefault();
    };
    dialog.onclose = () => dialog.remove();
    dialog.append(form);
    document.body.append(dialog);
    dialog.showModal();
  }
  function policyScope() {
    return actor.project === "local"
      ? "All local objective workers share these settings, including after reconnecting."
      : "Applies to all objective workers using your current credential, including after reconnecting. Separate agent keys have their own settings.";
  }
  function contribution() {
    const capped =
      policy.daily_limit != null && policy.used >= policy.daily_limit;
    return group(
      "contribution-settings",
      group(
        "contribution-copy",
        group(
          "actions",
          el("h3", "My contribution"),
          status(policy.paused ? "paused" : capped ? "capped" : "enabled"),
          el(
            "span",
            policy.used +
              (policy.daily_limit == null ? "" : " / " + policy.daily_limit) +
              ((policy.daily_limit ?? policy.used) === 1
                ? " start"
                : " starts") +
              " today · UTC",
            "muted",
          ),
        ),
        el("p", policyScope(), "muted"),
      ),
      button("Edit contribution", editContribution),
    );
  }
  function duration(seconds) {
    const s = Math.floor(seconds);
    if (s < 60) return s + "s";
    const minutes = Math.floor(s / 60);
    if (minutes < 60) return minutes + "m " + (s % 60) + "s";
    return Math.floor(minutes / 60) + "h " + (minutes % 60) + "m";
  }
  function activity() {
    return expandable(
      "objective-usage",
      "Objective stages · " +
        usage.started +
        (usage.started === 1 ? " start · " : " starts · ") +
        duration(usage.wall_seconds) +
        " elapsed today",
      group(
        "usage-list",
        el(
          "p",
          "Stages started on " +
            usage.day +
            " UTC, including retries. Elapsed time sums all leases, including running stages.",
          "muted",
        ),
        ...[usage, ...usage.by_harness].map((u) =>
          group(
            "usage-line",
            el("strong", u.harness || "Total"),
            el(
              "span",
              u.started +
                (u.started === 1 ? " start · " : " starts · ") +
                u.running +
                " running · " +
                u.succeeded +
                " submitted · " +
                u.failed +
                " failed · " +
                u.stopped +
                " stopped",
            ),
            el("strong", duration(u.wall_seconds)),
          ),
        ),
      ),
    );
  }
  function network() {
    const idle = workers.filter(
      (w) => w.status === "online" && !restriction(w),
    );
    const busy = workers.filter((w) => w.status === "busy").length;
    const paused = workers.filter(
      (w) => w.status === "online" && w.paused,
    ).length;
    const capped = available() - idle.length - busy - paused;
    const cores = idle.reduce((sum, w) => sum + w.cpu_cores, 0);
    const memory = idle.reduce((sum, w) => sum + w.memory_mib, 0);
    const controls = group("row", el("h2", "Project capacity"));
    if (lead())
      controls.append(
        button("Edit limits", () => {
          const f = $("#budget-form");
          for (const name of ["daily_limit", "concurrency"])
            f.elements.namedItem(name).value = budget[name];
          f.querySelector(".error").textContent = "";
          $("#budget-dialog").showModal();
        }),
      );
    const capacity = group(
      "surface fleet-panel",
      controls,
      group(
        "fleet-stats",
        stat(
          "Connected",
          available(),
          idle.length + " available · " + busy + " busy",
        ),
        stat(
          "Concurrent jobs",
          budget.running + " / " + budget.concurrency,
          "Active · project limit",
        ),
        stat(
          "Daily calls",
          budget.used + " / " + budget.daily_limit,
          "UTC · " + budget.day,
        ),
      ),
    );
    capacity.append(
      group(
        "capacity-note",
        el(
          "span",
          "Declared by available workers · " +
            cores +
            (cores === 1 ? " core · " : " cores · ") +
            (memory % 1024 ? memory + " MiB" : memory / 1024 + " GiB"),
        ),
        el("span", paused + " paused · " + capped + " capped"),
      ),
    );
    if (policy) capacity.append(contribution());
    if (usage) capacity.append(activity());
    const roster = group(
      "surface fleet-panel",
      group(
        "row",
        el("h2", "Workers"),
        button("Connect agent", showAgent, "primary", "cpu"),
      ),
    );
    const offline = workers
      .filter((w) => w.status === "offline")
      .sort((a, b) => b.last_seen.localeCompare(a.last_seen) || b.id - a.id);
    if (!available())
      roster.append(
        el(
          "p",
          "No agents connected. Connect an agent to start processing objectives.",
          "muted",
        ),
      );
    function workerRow(w) {
      const objective = objectives.find((o) =>
        liveJobs(o).some((j) => j.worker_id === w.id));
      const job = objective && liveJobs(objective).find((j) => j.worker_id === w.id);
      const info = group(
        "worker-name",
        el("strong", w.name),
        el(
          "small",
          (w.harness === w.model ? w.model : w.harness + " · " + w.model) +
            " · " +
            w.cpu_cores +
            " CPU · " +
            w.memory_mib +
            " MiB",
        ),
      );
      const row = group(
        "worker-entry",
        info,
        group(
          "stage-tags",
          ...[
            ...(w.restricted_to ? ["Objective #" + w.restricted_to] : []),
            ...w.stages,
            ...(w.parallel_capable ? ["parallel"] : []),
            ...(w.literature ? ["Crossref"] : []),
            ...(w.status === "busy" && restriction(w)
              ? [names[restriction(w)] + " after this stage"]
              : []),
          ].map((s) => el("span", s)),
        ),
        status(w.status === "online" ? restriction(w) || w.status : w.status),
        el("time", date(w.last_seen)),
      );
      if (w.status === "busy" && objective)
        info.append(
          button(
            idText(objective) + (job?.stage === "execute" && job.index != null
              ? " · Step " + (job.index + 1) : ""),
            () => {
              currentId = objective.id;
              navigate("objectives");
            },
            "text-btn",
          ),
        );
      return row;
    }
    for (const w of workers) {
      if (w.status !== "offline") roster.append(workerRow(w));
    }
    if (offline.length)
      roster.append(
        expandable(
          "offline-sessions",
          "Offline sessions (" + offline.length + ")",
          group(
            "stack",
            el(
              "p",
              "Most recent first. Reconnecting creates a new session.",
              "muted",
            ),
            ...offline.map(workerRow),
          ),
        ),
      );
    const setup = group(
      "surface fleet-panel connection-guide",
      el("h2", "Connect CPU workers"),
      el(
        "p",
        "Start these workers from the Research OS repository in separate terminals. The two analysts can run independent steps together. A separate reviewer checks the combined results. Each worker accepts up to 20 jobs in 15 minutes.",
      ),
    );
    if (actor.project !== "local")
      setup.append(
        el(
          "p",
          "Set RESEARCH_OS_URL to this workspace’s HTTPS origin and supply a distinct RESEARCH_OS_TOKEN in each terminal through your secret manager.",
        ),
      );
    for (const [name, stages] of [
      ["Research", "plan,execute"],
      ["Analyst", "execute"],
      ["Reviewer", "verify"],
    ]) {
      const cmd =
        "python3 node.py --name " +
        name +
        " --stages " +
        stages +
        " --watch-seconds 900 --limit 20";
      setup.append(
        group(
          "command-row",
          el("code", cmd),
          button("Copy", async () => {
            try {
              await navigator.clipboard.writeText(cmd);
              toast("Command copied");
            } catch {
              toast("Select the command to copy it manually.");
            }
          }),
        ),
      );
    }
    setup.append(
      el(
        "p",
        "For optional public bibliography lookups, add --allow-literature to the participating workers.",
      ),
    );
    const stack = group("stack", capacity, roster);
    if (agentKeys.length && lead() && actor.project !== "local") {
      const panel = group(
        "surface fleet-panel",
        el("h2", "Active agent tokens"),
      );
      for (const item of agentKeys) {
        panel.append(
          group(
            "worker-entry",
            group(
              "worker-name",
              el("strong", item.name),
              el("small", item.harness + " · " + item.model + " · #" + item.id),
            ),
            group(
              "stage-tags",
              ...(item.objective_id
                ? [el("span", "Objective #" + item.objective_id)]
                : []),
              ...item.stages.map((stage) => el("span", stage)),
            ),
            button("Revoke", async () => {
              if (!confirmRevoke(item.name)) return;
              try {
                await api("agent-keys/" + item.id + "/revoke", {});
                await refresh(true);
              } catch (err) {
                toast(err.message);
              }
            }),
            el("time", "Expires " + date(item.expires_at)),
          ),
        );
      }
      stack.append(panel);
    }
    stack.append(setup);
    return stack;
  }
  function confirmRevoke(name) {
    return confirm(
      "Revoke the token for " +
        name +
        "? Active stages will fail and may need another attempt.",
    );
  }
  function agentConfig() {
    const f = $("#agent-form").elements;
    return {
      harness: f.harness.value,
      model: f.model.value.trim(),
      name: f.agent_name.value.trim(),
      stages: f.role.value.split(","),
      ...(f.assignment.value
        ? { objective_id: Number(f.assignment.value) }
        : {}),
    };
  }
  function agentPresence() {
    const c = agentConfig();
    const match = workers.find(
      (w) =>
        w.status !== "offline" &&
        w.restricted_to === c.objective_id &&
        w.model === c.model &&
        w.name === c.name &&
        w.harness === c.harness &&
        c.stages.every((s) => w.stages.includes(s)),
    );
    $("#agent-presence").textContent = match
      ? "Matching agent connected · " + match.name
      : "Waiting for a matching agent";
  }
  function buildCommands() {
    const c = agentConfig(),
      f = $("#agent-form").elements;
    const custom = c.harness === "custom",
      path = f.executable.value.trim();
    $("#agent-path").hidden = !custom;
    $("#agent-guide").textContent = custom
      ? "Choose a trusted local program that reads a JSON brief from stdin and writes a JSON result to stdout. It runs with your user permissions."
      : "Sign in to " +
        (c.harness === "claude" ? "Claude Code" : "Codex CLI") +
        " on your computer. The provider receives the brief and evidence. Your local account pays for usage.";
    const commands = $("#agent-commands");
    const valid =
      /^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$/.test(c.model) &&
      !["cpu", "any"].includes(c.model) &&
      c.name &&
      (!custom || (path.startsWith("/") && !/[\r\n]/.test(path)));
    $("#agent-issue").disabled = !valid;
    agentPresence();
    if (!valid)
      return commands.replaceChildren(
        el(
          "small",
          "Enter an agent name, exact model ID" +
            (custom ? " and absolute executable path" : "") +
            " to see commands.",
        ),
      );
    // Treat operator input as literal arguments in a POSIX shell.
    const quote = (value) => "'" + value.replaceAll("'", "'\\''") + "'";
    const base =
      "python3 agent.pyz --url " +
      quote(location.origin) +
      " --name " +
      quote(c.name) +
      " --harness " +
      c.harness +
      " --model " +
      quote(c.model) +
      " --stages " +
      c.stages.join(",") +
      (custom ? " --executable " + quote(path) : "") +
      (actor.project !== "local" ? " --prompt-token" : "");
    const row = (label, cmd) =>
      group(
        "",
        el("strong", label),
        group(
          "command-row",
          el("code", cmd),
          button("Copy", async (e) => {
            const b = e.currentTarget;
            try {
              await navigator.clipboard.writeText(cmd);
              b.textContent = "Copied";
            } catch {
              b.textContent = "Copy manually";
            }
          }),
        ),
      );
    commands.replaceChildren(
      row("1 · Check setup without using the model", base + " --doctor"),
      row(
        "2 · Start for 15 minutes or 8 stages",
        base + " --allow-external --watch-seconds 900 --limit 8",
      ),
      el(
        "small",
        (c.objective_id
          ? "This token only accepts objective #" + c.objective_id + ". "
          : "The agent may accept any matching project objective. ") +
          "Each stage can use multiple provider requests. Press Ctrl+C to stop.",
      ),
    );
  }
  function agentSetup() {
    const d = $("#agent-dialog"),
      f = $("#agent-form"),
      fields = f.elements;
    const issue = $("#agent-issue"),
      revoke = $("#agent-revoke"),
      secret = $("#agent-secret"),
      error = f.querySelector(".error");
    let keyId = null,
      pending = false;
    const lock = (value) => {
      for (const field of f.querySelectorAll(
        ".agent-fields input, .agent-fields select, #agent-path input, #agent-target select",
      ))
        field.disabled = value;
    };
    function resetSecret() {
      keyId = null;
      lock(false);
      secret.hidden = true;
      secret.querySelector("input").value = "";
      issue.hidden = !lead();
    }
    d.onclose = resetSecret;
    d.oncancel = (e) => {
      if (pending) e.preventDefault();
    };
    f.onsubmit = (e) => e.preventDefault();
    f.oninput = () => {
      error.textContent = "";
      buildCommands();
    };
    fields.role.onchange = () => {
      if (["Analyst", "Reviewer"].includes(fields.agent_name.value))
        fields.agent_name.value =
          fields.role.value === "verify" ? "Reviewer" : "Analyst";
      if (fields.assignment.value) fields.assignment.onchange();
      else buildCommands();
    };
    fields.harness.onchange = () => {
      fields.model.value = "";
      fields.model.placeholder =
        fields.harness.value === "claude"
          ? "e.g. sonnet"
          : "Exact provider model ID";
      buildCommands();
    };
    async function changeKey() {
      if (pending || (keyId !== null && !confirmRevoke(agentConfig().name)))
        return;
      pending = true;
      lock(true);
      error.textContent = "";
      const buttons = f.querySelectorAll(
        "button[data-close], #agent-issue, #agent-revoke",
      );
      for (const b of buttons) b.disabled = true;
      try {
        if (keyId !== null) {
          await api("agent-keys/" + keyId + "/revoke", {});
          resetSecret();
          error.textContent = "Token revoked.";
        } else {
          const key = await api("agent-keys", agentConfig());
          keyId = key.id;
          issue.hidden = true;
          secret.hidden = false;
          secret.querySelector("input").value = key.token;
          $("#agent-expiry").textContent = "Expires " + date(key.expires_at);
          secret.querySelector("input").select();
        }
      } catch (err) {
        error.textContent = err.message;
      } finally {
        refresh(true);
        lock(keyId !== null);
        pending = false;
        for (const b of buttons) b.disabled = false;
      }
    }
    issue.onclick = revoke.onclick = changeKey;
    return () => {
      resetSecret();
      error.textContent = "";
      $("#agent-credentials").hidden = actor.project === "local";
      $("#agent-target").hidden = !lead();
      fields.assignment.replaceChildren(
        new Option("Any matching objective", ""),
      );
      for (const o of objectives.filter(
        (o) =>
          o.model !== "cpu" &&
          !o.literature_query &&
          ["planning", "executing", "verifying"].includes(o.status),
      )) {
        fields.assignment.add(
          new Option("#" + o.id + " · " + o.objective.slice(0, 60), o.id),
        );
      }
      fields.assignment.onchange = () => {
        const o = objectives.find(
          (o) => o.id === Number(fields.assignment.value),
        );
        if (o)
          fields.model.value =
            fields.role.value === "verify"
              ? o.verifier_model || o.model
              : o.model;
        buildCommands();
      };
      buildCommands();
      d.showModal();
    };
  }
  let showAgent;
  function modelOptions() {
    const f = $("#objective-form").elements;
    const external = $("#objective-mode").value === "external";
    const analyst = external ? f.model.value.trim() : "cpu",
      reviewer = external ? f.verifier_model.value.trim() || analyst : "cpu";
    const pool = workers.filter(
      (w) =>
        w.status !== "offline" &&
        !restriction(w) &&
        !w.restricted_to &&
        (external ? w.model !== "cpu" : w.model === "cpu") &&
        (!f.literature_query.value.trim() || w.literature) &&
        (w.cpu_cores ?? 1) >= (pin?.cpu_cores ?? 1) &&
        (w.memory_mib ?? 256) >= (pin?.memory_mib ?? 0),
    );
    const byStage = (stage) => pool.filter((w) => w.stages.includes(stage));
    const planning = byStage("plan"),
      executing = byStage("execute"),
      checking = byStage("verify");
    for (const [selector, input, rows] of [
      [
        "#analyst-models",
        f.model,
        planning.filter((p) => executing.some((e) => e.model === p.model)),
      ],
      ["#review-models", f.verifier_model, checking],
    ]) {
      const box = $(selector);
      box.hidden = !external || !!pin || !rows.length;
      box.replaceChildren(el("small", "Connected"));
      for (const model of new Set(rows.map((w) => w.model))) {
        const option = button(model, () => {
          input.value = model;
          modelOptions();
          input.focus();
        });
        option.setAttribute(
          "aria-pressed",
          String(input.value.trim() === model),
        );
        box.append(option);
      }
    }
    const note = $("#model-availability");
    note.hidden = false;
    const distinct = (w, v) =>
      w.id !== v.id && (!v.actor_id || v.actor_id !== w.actor_id);
    const analysts = [planning, executing].map((group) =>
      group.filter((w) => w.model === analyst),
    );
    const parallel = f.parallel.checked;
    const compatible = (w) => !parallel || w.parallel_capable;
    const reviewers = checking.filter((v) => v.model === reviewer &&
      analysts.every((stage) => stage.some((w) => distinct(w, v))));
    const ready = reviewers.filter((v) =>
      analysts.every((stage) => stage.some((w) => distinct(w, v) && compatible(w))));
    const runners = Math.max(0, ...ready.map((v) =>
      analysts[1].filter((w) => compatible(w) && distinct(w, v)).length));
    note.dataset.ready = String(ready.length > 0);
    note.textContent = ready.length
      ? "Connected agents cover planning, execution and independent verification." +
        (parallel ? (runners === 1
          ? " Connect another execution worker to run steps together."
          : " Up to " + runners + " workers can execute steps, subject to project limits.") : "")
      : !analyst
        ? "Choose a connected model or type an ID to queue work for a future agent."
        : analysts.some((stage) => !stage.length)
          ? "Waiting for agents to plan and execute with " +
            analyst +
            ". You can still queue this objective."
          : reviewers.length
            ? "Connected agents need an updated runner for parallel dispatch. Reconnect them or choose sequential execution."
          : "Waiting for an independent verifier using " +
            reviewer +
            ". Connect a separate reviewer in Worker network.";
  }
  function mode() {
    modelOptions();
    const external = $("#objective-mode").value === "external";
    $("#verifier-label").hidden = !external;
    $("#verifier-label input").disabled = !external;
    $("#external-label").hidden = !external;
    $("#external-label input").disabled = !external;
    $("#mode-advice").textContent = external
      ? "Workers matching this model may send the brief and evidence to a provider. Use approved data and a model available to an independent verifier."
      : "Use one or two labeled numeric samples in the context. Two distinct CPU workers are needed for independent verification.";
  }
  let pin = null,
    citation = null;
  function prepareBrief(recipe = null, source = null) {
    const f = $("#objective-form");
    if (pin || citation || recipe || source) f.reset();
    pin = recipe;
    citation = source;
    const label = $("#attached-source");
    label.hidden = !pin && !citation;
    label.textContent = pin
      ? pin.title + " · v" + pin.version + " · " + pin.digest.slice(0, 12)
      : citation
        ? "Attached evidence · " + source.title + " · " + source.status
        : "";
    $("#load-example").hidden = !!(pin || citation);
    $("#objective-mode").disabled = !!pin || !!citation;
    $("#literature-options").hidden = !!citation;
    for (const key of [
      "objective",
      "model",
      "verifier_model",
      "literature_query",
    ])
      f.elements[key].readOnly = !!pin;
    for (const [key, limit] of [
      ["timeout", 300],
      ["budget", 15],
      ["max_steps", 6],
    ])
      f.elements[key].max = pin ? pin[key] : limit;
    if (pin) {
      for (const key of [
        "objective",
        "context",
        "model",
        "literature_query",
        "timeout",
        "budget",
        "max_steps",
      ])
        f.elements[key].value = pin[key];
      $("#objective-mode").value = pin.model === "cpu" ? "cpu" : "external";
      $("#literature-options").open = !!pin.literature_query;
    }
    if (citation) {
      $("#objective-mode").value = "external";
      f.elements.context.placeholder =
        "The selected source will be appended with its ID, status and evidence. Add optional context here.";
    } else
      f.elements.context.placeholder =
        "Include observations, assumptions and the evidence needed for a decision.";
  }
  window.launchHarness = (row) => {
    prepareBrief(row);
    compose(false, true);
  };
  window.useKnowledge = (node) => {
    prepareBrief(null, node);
    compose(false, true);
  };
  function loadExample() {
    const f = $("#objective-form");
    f.reset();
    $("#literature-options").open = false;
    $("#literature-options summary").textContent = "Optional literature search";
    f.elements.objective.value = example.objective;
    f.elements.context.value = example.context;
    $("#objective-mode").value = "cpu";
    mode();
  }
  function compose(sample = false, prepared = false) {
    if (!prepared) prepareBrief();
    const f = $("#objective-form");
    f.querySelector(".error").textContent = "";
    $("#literature-options summary").textContent =
      f.elements.literature_query.value.trim()
        ? "Crossref search enabled"
        : "Optional literature search";
    if (sample) loadExample();
    mode();
    $("#objective-dialog").showModal();
    if (Object.hasOwn(extras, view)) {
      api("workers")
        .then((rows) => {
          if ($("#objective-dialog").open && Object.hasOwn(extras, view)) {
            workers = rows;
            modelOptions();
          }
        })
        .catch(() => {
          $("#model-availability").textContent =
            "Worker availability unavailable.";
        });
    }
  }
  function bindForm(id, fn) {
    $("#" + id + "-form").onsubmit = async (e) => {
      e.preventDefault();
      const form = e.target,
        error = form.querySelector(".error");
      error.textContent = "";
      e.submitter.disabled = true;
      try {
        const input = Object.fromEntries(new FormData(form));
        const result = await fn(input, form);
        form.closest("dialog").close();
        form.reset();
        if (id === "objective") {
          pendingPayload = null;
          objectives = [
            result,
            ...objectives.filter((o) => o.id !== result.id),
          ];
          currentId = result.id;
          navigate("objectives");
          toast("Objective posted");
        } else await refresh(true);
      } catch (err) {
        error.textContent = err.message;
      } finally {
        e.submitter.disabled = false;
      }
    };
  }
  function bind() {
    showAgent = agentSetup();
    for (const name of ["model", "verifier_model"])
      $("#objective-form").elements[name].oninput = modelOptions;
    $("#new-objective").onclick = () => compose();
    $("#new-objective").prepend(icon("goal"));
    $("#load-example").onclick = loadExample;
    $("#objective-mode").onchange = mode;
    $("#objective-form").elements.parallel.onchange = modelOptions;
    $("#objective-form [name=literature_query]").oninput = (e) => {
      modelOptions();
      $("#literature-options summary").textContent = e.target.value.trim()
        ? "Crossref search enabled"
        : "Optional literature search";
    };
    for (const b of document.querySelectorAll("[data-close]"))
      b.onclick = () => b.closest("dialog").close();
    bindForm("objective", (data) => {
      data.parallel = data.parallel === "on";
      for (const k of ["budget", "timeout", "max_steps"])
        data[k] = Number(data[k]);
      if (data.budget < data.max_steps + 2)
        throw new Error(
          "Allow at least two more calls than the maximum number of steps.",
        );
      if ($("#objective-mode").value === "cpu") data.model = "cpu";
      else if (!data.model.trim() || data.model.trim() === "cpu")
        throw new Error("Choose a specific external model.");
      data.model = data.model.trim();
      if (data.verifier_model?.trim())
        data.verifier_model = data.verifier_model.trim();
      else delete data.verifier_model;
      data.literature_query = data.literature_query.trim();
      if (!data.literature_query) delete data.literature_query;
      else if (data.timeout < 30)
        throw new Error("Allow at least 30 seconds per call for Crossref.");
      if (pin) {
        data.harness_id = pin.id;
        data.harness_digest = pin.digest;
      }
      if (citation) data.knowledge_ids = [citation.id];
      const payload = JSON.stringify(data);
      if (pendingPayload !== payload) {
        pendingPayload = payload;
        requestKey = crypto.randomUUID();
      }
      return api("objectives", { ...data, request_key: requestKey });
    });
    bindForm("budget", (data) =>
      api("budget", {
        daily_limit: Number(data.daily_limit),
        concurrency: Number(data.concurrency),
      }),
    );
    bindForm("stop", (_, form) =>
      api("objectives/" + form.dataset.objective + "/cancel", {}),
    );
  }
  return { initialView, isView, bind, fetchData, update, render };
})();
