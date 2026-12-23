"use strict";

// The Mac app supplies the bridge. Only ask for tool presence on first run or
// explicit refresh. History selection and process launch remain separate actions.
window.studioUI = (() => {
  const bridge = () => window.webkit?.messageHandlers?.researchOS;
  const enabled = () =>
    window.researchStudio === true && typeof bridge()?.postMessage === "function";
  let tools;
  const recommended = (fallback) =>
    tools && !tools[fallback] && tools[fallback === "codex" ? "claude" : "codex"]
      ? fallback === "codex" ? "claude" : "codex"
      : fallback;

  function access() {
    const section = group("studio-access");
    for (const [heading, detail] of [
      ["Lab server", "Saved messages, imported selections, files and results are stored on the lab server. Its administrators can access them."],
      ["This Mac", "The app starts installed tools here. Import copies selected text into a new session. Later edits to the original conversation do not sync."],
      ["Agent provider", "Running a turn can send session context and workspace files to the provider through your signed-in account. Usage limits and charges apply."],
    ]) {
      section.append(group("studio-access-row", el("strong", heading), el("p", detail)));
    }
    section.append(el("p", "Your web dashboard shows research progress, accepted findings, final syntheses and answers you save. Removing an answer from the dashboard leaves it in this session.", "studio-dashboard-note"));
    return section;
  }

  function capabilities() {
    const list = group("studio-tools");
    const status = el("small");
    status.setAttribute("role", "status");
    const recheck = button("Check again", inspect, "text-btn", "refresh");
    async function inspect() {
      recheck.disabled = true;
      status.textContent = "Checking installed tools…";
      list.replaceChildren();
      try {
        const result = await bridge().postMessage({action: "status"});
        if (!result || !["codex", "claude", "python"].every((key) => typeof result[key] === "boolean"))
          throw Error("Unexpected discovery response");
        tools = result;
        for (const [id, label] of [
          ["codex", "Codex"], ["claude", "Claude Code"],
          ["python", "Python 3.11+"], ["docker", "Docker CLI"],
        ]) {
          const known = typeof result[id] === "boolean";
          list.append(group("studio-tool", el("span", label),
            el("small", !known ? "Unknown" : result[id] ? "Detected" : "Not found",
              result[id] ? "studio-found" : "")));
        }
        status.textContent = !result.python
          ? "Install Python 3.11 or newer before starting an agent. You can still save a session."
          : !(result.codex || result.claude)
            ? "Install and sign in to Codex or Claude Code. You can still save a session."
            : "Sign-in and model access are checked on first use. Only Python experiments require Docker and the pinned image.";
      } catch {
        tools = undefined;
        status.textContent = "Couldn’t check this Mac. You can save a session and connect an agent later.";
      } finally {
        recheck.disabled = false;
      }
    }
    const box = group("studio-machine",
      group("row", el("h3", "Tools on this Mac"), recheck),
      list, status);
    inspect();
    return box;
  }

  function settings(dialog) {
    const control = button("Studio settings", () => {
      const {body, d, close} = dialog("Studio settings");
      close.textContent = "Close";
      body.append(capabilities(), el("h3", "Where your work goes"), access());
      d.showModal();
    }, "", "cpu");
    control.dataset.rsAction = "settings";
    return control;
  }

  function welcome({create, bring, sharedButton, pending, example, rehearse}) {
    example.textContent = "Try a sample question";
    const intro = group("studio-intro",
      el("small", "RESEARCH STUDIO", "ref"),
      el("h2", "What would you like to investigate?"),
      el("p", "Start a question with Codex or Claude Code on this Mac, or bring selected messages from a previous conversation."),
      group("actions", create, bring),
      group("studio-examples", example, rehearse));
    const shared = group("rs-invitation",
      group("rs-symbol", icon("note", 21)),
      group("rs-guide-text", el("h3", pending
        ? (pending === 1 ? "One task needs your attention" : pending + " tasks need your attention")
        : "Continue a collaborator’s work"),
      el("p", "Review the shared brief and evidence before starting your own copy.")),
      group("actions", sharedButton, capacity.settingsButton()));
    const main = group("surface studio-welcome",
      group("studio-start", intro, capabilities()),
      group("studio-disclosure", el("h3", "Where your work goes"), access()));
    if (!pending) main.append(shared);
    else shared.classList.add("surface", "rs-priority");
    return pending ? group("rs-welcome-stack", shared, main) : main;
  }

  function setup(body, fields, imported) {
    // Show the exact imported turns again at the final save boundary.
    if (imported) {
      const review = el("details", null, "studio-selection");
      review.append(el("summary", "Review selected text"));
      for (const m of imported.messages)
        review.append(el("strong", m.role === "user" ? "You" : "Assistant"), el("pre", m.text));
      body.append(review);
    }
    const note = el("small", "", "studio-note");
    const describe = () => {
      const provider = fields.harness.value;
      const target = provider === "codex" ? "Codex" : provider === "claude" ? "Claude Code" : "your custom agent";
      note.textContent = "Saving stores this session on the lab server, where administrators can access it. " +
        (provider === "custom"
          ? "Connect your own runner after saving."
          : "Running " + target + " uses your local account and can send the conversation and files to its provider.");
    };
    fields.harness.addEventListener("change", describe);
    describe();
    body.append(note);
  }

  function dashboardAction(session, message) {
    const saved = session.dashboard_messages?.includes(message.id) || false;
    const control = button(saved ? "Remove from dashboard" : "Save to dashboard", async () => {
      if (control.disabled) return;
      control.disabled = true;
      try {
        await api("sessions/" + session.id + "/dashboard", {
          message_id: message.id, visible: !saved,
        });
        toast(saved ? "Removed from your dashboard" : "Saved to your dashboard · Not published to the lab");
        await refresh(true);
      } catch (error) {
        toast(error.message);
      } finally {
        control.disabled = false;
      }
    }, "rs-delegate studio-save", saved ? "check" : "book");
    control.title = "Only on your dashboard. This does not publish the answer to your lab.";
    return control;
  }
  return {enabled, recommended, welcome, settings, setup, dashboardAction};
})();
