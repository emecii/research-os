"use strict";
// The native app exposes this bridge only to the trusted board's main frame.
// Ordinary browsers never request credentials or start processes automatically.
const desktopLaunch = (() => {
  const bridge = window.webkit?.messageHandlers?.researchOS;
  const native = !!bridge && typeof bridge.postMessage === "function";
  const send = (action, params = {}) =>
    bridge.postMessage({ action, ...params });
  const available = (s) => native && ["codex", "claude"].includes(s.harness);
  const title = (h) => (h === "codex" ? "Codex" : "Claude Code");
  const pending = new Set();
  const intro = () =>
    native
      ? "Start an installed agent on this Mac or save the session for later. Provider usage is billed to your local account."
      : "This browser saves your research in the lab. To run it, use Research OS for Mac or choose Connect agent for terminal setup.";
  const waiting = (s) =>
    available(s)
      ? "Question saved. Choose Agent on this Mac to start " +
        title(s.harness) +
        "."
      : "Question saved. Open Research OS for Mac or choose Connect agent to run it on your computer.";
  function check(state, harness, experiments) {
    if (!state.python) return "Install Python 3.11 or newer on this Mac.";
    if (!state[harness])
      return "Install " + title(harness) + " and sign in on this Mac.";
    if (experiments && !state.docker)
      return "Install Docker Desktop to run Python experiments.";
    return "";
  }
  function choices(container, initial = false) {
    function option(label, checked) {
      const input = el("input");
      input.type = "checkbox";
      input.checked = checked;
      const labelNode = el("label", null, "rs-check");
      labelNode.append(input, el("span", label));
      container.append(labelNode);
      return input;
    }
    const experiments = option("Enable isolated Python experiments", initial);
    const autonomy = option(
      "Allow autonomous experiments within approved budgets",
      false,
    );
    experiments.onchange = () => {
      autonomy.disabled = !experiments.checked;
      if (autonomy.disabled) autonomy.checked = false;
    };
    experiments.onchange();
    return () => ({
      experiments: experiments.checked,
      autonomy: autonomy.checked,
    });
  }
  async function start(s, options, replace = false) {
    if (pending.has(s.id)) return;
    pending.add(s.id);
    try {
      const state = await send("status");
      const issue = check(state, s.harness, options.experiments);
      if (issue) throw new Error(issue);
      if (!replace && (s.connected || state.sessions.includes(s.id))) return;
      const key = await api(
        "sessions/" + s.id + "/key",
        replace ? {} : { if_idle: true },
      );
      try {
        await send("start", {
          session: s.id,
          harness: s.harness,
          model: s.model,
          token: key.token,
          ...options,
        });
      } catch {
        await api("sessions/" + s.id + "/disconnect", { key_id: key.id }).catch(
          () => {},
        );
        throw new Error(
          "Local start cancelled or unavailable. Your research is saved. Choose Agent on this Mac to try again.",
        );
      }
      toast("Starting " + title(s.harness) + " on this Mac");
    } finally {
      pending.delete(s.id);
    }
  }
  function configure(body, fields) {
    if (!native) return async () => {};
    const box = group("rs-notice");
    const launch = el("input");
    launch.type = "checkbox";
    launch.checked = true;
    const label = el("label", null, "rs-check");
    const note = el("small", "Checking this Mac…");
    const permissions = group("stack");
    const options = choices(permissions);
    label.append(launch, el("span", "Start on this Mac"));
    box.append(label, note, permissions);
    body.append(box);
    let state;
    function update() {
      const h = fields.harness.value;
      box.hidden = h === "custom";
      const problem = state ? check(state, h, false) : "";
      launch.disabled = !!problem;
      permissions.hidden = !launch.checked || launch.disabled;
      if (state)
        note.textContent =
          problem ||
          title(h) +
            " detected · " +
            (launch.checked
              ? "Runs while the app is open. Your provider receives this session’s context and files."
              : "You can start it later.");
    }
    launch.onchange = update;
    fields.harness.addEventListener("change", update);
    send("status")
      .then((r) => {
        state = r;
        update();
      })
      .catch(() => {
        note.textContent =
          "Could not check this Mac. Your session can still be saved.";
      });
    return async (s) => {
      if (!available(s) || !launch.checked) return;
      try {
        await start(s, options());
      } catch (e) {
        toast(e.message);
      }
    };
  }
  async function manage(s, experiments = false) {
    const d = el("dialog", null, "rs-dialog session-pair");
    const box = group("stack");
    const done = button("Close", () => d.close());
    const info = el("p", "Checking local agents…");
    const err = el("small", null, "error");
    err.setAttribute("role", "alert");
    box.append(
      group("row", el("h2", title(s.harness) + " on this Mac"), done),
      info,
    );
    const options = choices(box, experiments);
    box.append(
      el(
        "small",
        "The agent runs while the app is open. Your provider receives session context and files. Experiments require Docker and the pinned image.",
      ),
      err,
    );
    const actions = group("actions");
    box.append(
      actions,
      button("Terminal or login companion", () => {
        d.close();
        connectSession(s, experiments, true);
      }),
    );
    d.append(box);
    document.body.append(d);
    d.onclose = () => d.remove();
    d.showModal();
    try {
      const state = await send("status");
      const here = state.sessions.includes(s.id);
      const issue = check(state, s.harness, false);
      info.textContent =
        issue ||
        (here
          ? "Local agent · " + (state.states?.[s.id] || "starting")
          : s.connected
            ? "Connected on another runner."
            : "Ready to start with " + s.model + ".");
      const go = button(
        here ? "Restart agent" : "Start agent",
        async () => {
          go.disabled = true;
          try {
            if (
              (s.connected || here) &&
              !confirm(
                "Replace the current agent? An active turn may be interrupted.",
              )
            )
              return;
            if (here) await send("stop", { session: s.id });
            await start(s, options(), s.connected || here);
            d.close();
          } catch (e) {
            err.textContent = e.message;
          } finally {
            go.disabled = false;
          }
        },
        "primary",
        "run",
      );
      go.disabled = !!issue;
      actions.append(go);
      if (here)
        actions.append(
          button(
            "Stop agent",
            async () => {
              try {
                await send("stop", { session: s.id });
                await api("sessions/" + s.id + "/disconnect", {});
                d.close();
                await refresh(true);
              } catch (e) {
                err.textContent = e.message;
              }
            },
            "danger",
          ),
        );
    } catch {
      err.textContent =
        "Could not reach the Mac app. Reopen it or use the terminal option.";
    }
  }
  const control = (s) =>
    button(
      available(s) ? "Agent on this Mac" : "Connect agent",
      () => connectSession(s),
      "",
      "cpu",
    );
  async function stopAll() {
    if (native)
      try {
        await send("stopAll");
      } catch {
        toast("Close Research OS to stop local agents.");
      }
  }
  return { available, configure, control, manage, waiting, intro, stopAll };
})();
