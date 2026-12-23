"use strict";

let openExperimentRun;

// Keep raw program and log text inert, including when a collaborator supplies it.
function sessionExperiments(session, { dialog, download, busy }) {
  const path = "sessions/" + session.id + "/";
  const active = (run) => ["queued", "running"].includes(run.status);
  const runs = [...(session.experiments || [])].sort((a, b) => b.id - a.id);
  const ready = session.experiment_connected;
  const running = runs.some(active);
  if (openExperimentRun?.sessionId === session.id)
    openExperimentRun.update(session, runs);
  const state = (run) => run.status[0].toUpperCase() + run.status.slice(1);
  const again = (run) =>
    run.replay_of ? " · Replay of #" + run.replay_of : "";
  const when = (run) =>
    date(
      typeof run.created_at === "number"
        ? run.created_at * 1000
        : run.created_at,
    );
  function notice(currentSession = session) {
    return group(
      "rs-notice",
      el("strong", "Waiting for Docker"),
      el(
        "span",
        "Queued runs start when you connect an agent with experiments enabled.",
      ),
      button("Set up runner", () => connectSession(currentSession, true), "", "cpu"),
    );
  }
  function create() {
    const { body, d, action } = dialog("New experiment");
    d.classList.add("exp-dialog");
    const source = el("textarea", null, "rs-code");
    source.name = "script";
    source.required = true;
    source.spellcheck = false;
    source.rows = 9;
    source.placeholder = 'print("Ready")';
    source.setAttribute("aria-label", "Python script");
    const template = [
      "from pathlib import Path",
      "",
      'rows = ["n,sum,square"]',
      "for n in range(1, 101):",
      "    total = sum(range(1, 2*n, 2))",
      "    assert total == n**2",
      '    rows.append(f"{n},{total},{n**2}")',
      'Path("output/squares.csv").write_text("\\n".join(rows))',
      'print("Verified the first 100 squares.")',
    ].join("\n");
    const examples = el("select");
    examples.setAttribute("aria-label", "Load script");
    examples.add(new Option("Load script…", ""));
    examples.add(new Option("Example · First 100 squares", "example"));
    session.files.forEach((file, i) => {
      if (/\.py$/i.test(file.name)) examples.add(new Option(file.name, i));
    });
    examples.onchange = () => {
      if (!examples.value) return;
      if (!source.value.trim() || confirm("Replace the current script?")) {
        source.value =
          examples.value === "example"
            ? template
            : session.files[examples.value].content;
        source.focus();
      }
      examples.value = "";
    };
    body.append(
      group(
        "rs-notice",
        el("strong", "Python 3.12 · Standard library"),
        el(
          "span",
          "Docker on your computer · No network · 1 CPU · 256 MiB · 20 seconds",
        ),
      ),
      group("row exp-load", el("strong", "experiment.py"), examples),
      source,
      el(
        "small",
        "Read selected files from the working directory. Write up to 8 UTF-8 files directly into output/ (32,000 bytes total).",
      ),
    );
    const inputs = session.files.filter(
      (f) => !["experiment.py", "output"].includes(f.name.toLowerCase()),
    );
    if (inputs.length) {
      const options = group("rs-picker");
      for (const file of inputs) {
        const option = el("label", null, "rs-check");
        const check = el("input");
        check.type = "checkbox";
        check.name = "files";
        check.value = file.name;
        option.append(check, el("span", file.name));
        options.append(option);
      }
      body.append(el("strong", "Input files · Select up to 19"), options);
    }
    body.append(
      el(
        "small",
        "The run record saves the script, selected inputs, logs and outputs. Only add data you can store in this lab.",
      ),
    );
    if (!ready) body.append(notice());
    action(ready ? "Run experiment" : "Queue experiment", async (v, form) => {
      await api(path + "experiment", {
        script: v.script,
        files: form.getAll("files"),
      });
      return () => refresh(true);
    });
    d.showModal();
  }
  function preview(label, filename, content, digest) {
    const detail = el("details");
    detail.append(el("summary", label), el("pre", content));
    if (digest) detail.append(el("small", "SHA-256 · " + digest));
    detail.append(
      button(
        "Download " + filename,
        () => download(filename, content),
        "",
        "download",
      ),
    );
    return detail;
  }
  async function inspect(summary) {
    const { body, d, action, close, error, actions } = dialog(
      "Experiment #" + summary.id,
    );
    close.textContent = "Close";
    d.classList.add("exp-dialog");
    body.append(el("small", "Loading run record…"));
    d.showModal();
    let currentSession = session;
    let currentRuns = runs;
    let status = summary.status;
    let pending = false;
    let requested = false;
    const panel = {
      sessionId: session.id,
      update(nextSession, nextRuns) {
        if (!d.open || !active({ status })) return;
        currentSession = nextSession;
        currentRuns = nextRuns;
        const latest = nextRuns.find((r) => r.id === summary.id);
        if (latest && latest.status !== status) load();
      },
    };
    openExperimentRun = panel;
    d.addEventListener("close", () => {
      if (openExperimentRun === panel) openExperimentRun = null;
    });
    const runAction = (label, route, cls = "") =>
      action(
        label,
        async (values) => {
          const request = { id: summary.id };
          if (route === "import") request.include_inputs = values.include_inputs === "on";
          await api(path + route, request);
          return async () => {
            await refresh(true);
            if (route === "import")
              toast("Experiment added to workspace files");
          };
        },
        cls,
      );
    function renderRun(run) {
      const expanded = new Set(
        [...body.querySelectorAll("details[open] summary")].map((node) => node.textContent),
      );
      for (const control of [...actions.children]) {
        if (control !== close) control.remove();
      }
      error.textContent = "";
      const result = run.result;
      body.replaceChildren(
        group(
          "row",
          el("strong", state(run) + again(run)),
          el("small", when(run)),
        ),
      );
      if (active(run)) {
        if (!currentSession.experiment_connected && run.status === "queued")
          body.append(notice(currentSession));
        body.append(button("Refresh run", load, "", "refresh"));
        if (currentSession.loop?.active) {
          body.append(
            el(
              "small",
              "Use Stop loop in the session to end this run and all remaining work.",
            ),
          );
        } else runAction("Cancel run", "cancel-experiment", "danger");
      }
      if (run.error) body.append(el("p", run.error, "error"));
      if (typeof run.match === "boolean") {
        body.append(
          el(
            "p",
            run.match
              ? "Results match the original run."
              : "Results differ from the original run.",
            "rs-notice",
          ),
        );
      }
      if (result) {
        body.append(
          el(
            "small",
            [
              "Exit " + result.exit_code,
              result.duration_ms + " ms",
              result.platform,
            ]
              .filter(Boolean)
              .join(" · "),
          ),
        );
        if (result.stdout)
          body.append(
            el("strong", "Standard output"),
            el("pre", result.stdout),
          );
        if (result.stderr)
          body.append(el("strong", "Standard error"), el("pre", result.stderr));
        if (result.files?.length) {
          body.append(el("strong", "Captured files · " + result.files.length));
          for (const f of result.files)
            body.append(preview(f.name, f.name, f.content, f.sha256));
        }
        const image = el("details");
        image.append(
          el("summary", "Runtime image"),
          el(
            "pre",
            [result.image_digest, result.image_id].filter(Boolean).join("\n"),
          ),
        );
        body.append(image);
      }
      body.append(
        preview(
          "Python script",
          "experiment.py",
          run.script,
          run.script_sha256,
        ),
      );
      for (const f of run.inputs)
        body.append(
          preview(
            "Input · " + f.name,
            f.name,
            f.content,
            run.input_sha256[f.name],
          ),
        );
      body.append(
        button(
          "Download run record",
          () =>
            download("run-" + run.id + ".json", JSON.stringify(run, null, 2)),
          "",
          "download",
        ),
      );
      if (!active(run)) {
        if (!currentSession.experiment_connected)
          body.append(
            el(
              "small",
              "Replays wait for an agent with Docker experiments enabled.",
            ),
          );
        const replay = runAction("Reproduce run", "replay");
        replay.disabled =
          !!currentSession.loop?.active ||
          currentRuns.some((r) => r.id !== run.id && active(r));
        if (run.status === "completed") {
          body.append(
            el(
              "small",
              busy(currentSession)
                ? "Wait for the agent to finish before importing."
                : "Add the manifest, script and output files to this workspace. Future agent turns include these files.",
            ),
          );
          if (run.inputs.length) {
            const input = el("input");
            input.type = "checkbox";
            input.name = "include_inputs";
            input.disabled = busy(currentSession);
            const label = el("label", null, "rs-check");
            label.append(input, el("span", "Include frozen inputs in the manifest"));
            body.append(
              label,
              el(
                "small",
                "This copies the original input contents to the workspace. Future agent turns can read them, and sharing the manifest shares those contents. Workspace file limits apply.",
              ),
            );
          }
          runAction("Add to workspace", "import", "primary").disabled =
            busy(currentSession);
        }
      }
      for (const node of body.querySelectorAll("details > summary"))
        node.parentElement.open = expanded.has(node.textContent);
    }
    async function load() {
      if (pending) {
        requested = true;
        return;
      }
      pending = true;
      try {
        const run = await api(path + "experiment/" + summary.id);
        if (!d.open) return;
        status = run.status;
        renderRun(run);
      } catch (e) {
        if (d.open) error.textContent = e.message;
      } finally {
        pending = false;
        if (requested && d.open && active({ status })) {
          requested = false;
          void load();
        }
      }
    }
    await load();
  }
  const add = button("New run", create, "", "plus");
  add.disabled = running || !!session.loop?.active;
  const card = group(
    "surface rs-block exp-card",
    group("row", el("h3", "Experiments · " + runs.length), add),
  );
  if (ready)
    card.append(
      group("actions", icon("cpu"), el("small", "Docker runner connected")),
    );
  else
    card.append(
      button(
        "Set up experiments",
        () => connectSession(session, true),
        "",
        "cpu",
      ),
    );
  if (!runs.length)
    card.append(
      el(
        "small",
        "Run Python in an isolated container. Save the inputs, logs and output files together.",
      ),
    );
  else {
    const history = group("exp-history");
    for (const r of runs) {
      const item = button("", () => inspect(r), "rs-item");
      item.dataset.experiment = r.id;
      item.append(
        el("span", null, "exp-dot exp-" + r.status),
        group(
          "",
          el("strong", "Run #" + r.id + " · " + state(r)),
          el("small", when(r) + again(r)),
        ),
      );
      if (typeof r.match === "boolean")
        item.lastChild.append(
          el("small", r.match ? "Results match" : "Results differ"),
        );
      history.append(item);
    }
    card.append(history);
  }
  return card;
}
