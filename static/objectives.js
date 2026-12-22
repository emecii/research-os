"use strict";
const research = (() => {
  let objectives = [],
    workers = [],
    budget,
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
  };
  const initialView = () => {
    const v = new URLSearchParams(location.search).get("view");
    return isView(v) ? v : "all";
  };
  const extras = { store: "harnesses", graph: "knowledge" };
  const isView = (v) => ["objectives", "workers", "graph", "store"].includes(v);
  const pages = new Map();
  const fetchData = (v) =>
    Object.hasOwn(extras, v)
      ? api(extras[v]).then((payload) => ({ page: v, payload }))
      : isView(v)
        ? Promise.all([api("objectives"), api("workers"), api("budget")])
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
    [objectives, workers, budget] = data;
    return true;
  }
  function status(value) {
    const style =
      {
        supported: "accepted",
        online: "accepted",
        inconclusive: "review",
        blocked: "review",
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
            ? "Give the lab a question and the data to investigate it. Workers plan the analysis, run each step and check the results independently."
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
    const stages = group("stage-strip");
    for (const [i, label] of ["Plan", "Execute", "Verify"].entries()) {
      const done = [
        o.steps.length,
        o.results.length && o.results.length === o.steps.length,
        o.verification,
      ][i];
      const now = o.status === ["planning", "executing", "verifying"][i];
      const value =
        i === 1 && o.steps.length
          ? " · " + o.results.length + "/" + o.steps.length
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
          w.model === target &&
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
      if (budget.running >= budget.concurrency)
        hint = "All project slots are in use.";
      if (budget.used >= budget.daily_limit)
        hint = "The daily call limit has been reached.";
      if (o.active) hint = o.active.name + " is working on this objective.";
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
      const plan = group("research-plan", el("h3", "Research plan"));
      for (const [i, step] of o.steps.entries()) {
        const result = o.results[i];
        const body = group(
          "step-body",
          el("strong", step.title),
          el("p", step.instruction, "muted"),
        );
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
            "plan-step",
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
                o.results[i].summary,
                o.results[i].evidence,
              ),
            );
            lines.push(
              "Worker calls",
              ...o.attempts.map((a) =>
                [a.started_at, a.stage, a.name, a.model, a.outcome].join(" · "),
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
  function network() {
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
          "Workers",
          available() + " / " + workers.length,
          "Connected · total registered",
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
    const roster = group("surface fleet-panel", el("h2", "Workers"));
    if (!workers.length)
      roster.append(
        el(
          "p",
          "Connect a worker below to start processing objectives.",
          "muted",
        ),
      );
    for (const w of workers) {
      const objective = objectives.find((o) => o.active?.worker_id === w.id);
      const info = group(
        "worker-name",
        el("strong", w.name),
        el(
          "small",
          w.harness +
            " · " +
            w.model +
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
          ...[...w.stages, ...(w.literature ? ["Crossref"] : [])].map((s) =>
            el("span", s),
          ),
        ),
        status(w.status),
        el("time", date(w.last_seen)),
      );
      if (w.status === "busy" && objective)
        info.append(
          button(
            idText(objective),
            () => {
              currentId = objective.id;
              navigate("objectives");
            },
            "text-btn",
          ),
        );
      roster.append(row);
    }
    const setup = group(
      "surface fleet-panel connection-guide",
      el("h2", "Connect CPU workers"),
      el(
        "p",
        "Run these commands from the Research OS repository in separate terminals. Each worker accepts up to 20 jobs in 15 minutes. Verification requires a different worker from the contributors.",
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
    return group("stack", capacity, roster, setup);
  }
  function mode() {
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
    $("#new-objective").onclick = () => compose();
    $("#new-objective").prepend(icon("goal"));
    $("#load-example").onclick = loadExample;
    $("#objective-mode").onchange = mode;
    $("#objective-form [name=literature_query]").oninput = (e) => {
      $("#literature-options summary").textContent = e.target.value.trim()
        ? "Crossref search enabled"
        : "Optional literature search";
    };
    for (const b of document.querySelectorAll("[data-close]"))
      b.onclick = () => b.closest("dialog").close();
    bindForm("objective", (data) => {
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
