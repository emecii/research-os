"use strict";
// Keep model content inert. No embedded resources, HTML or executable URLs.
const renderResearchText = (() => {
  const md = window
    .markdownit({ html: false, linkify: false, breaks: true, maxNesting: 24 })
    .disable(["image", "autolink", "link", "reference"]);
  md.inline.ruler.before("escape", "math", (state, silent) => {
    const pos = state.pos;
    for (const [start, end] of [
      ["\\(", "\\)"],
      ["\\[", "\\]"],
      ["$$", "$$"],
      ["$", "$"],
    ]) {
      if (!state.src.startsWith(start, pos)) continue;
      const first = pos + start.length;
      const stop = state.src.indexOf(end, first);
      if (stop <= first || stop - first > 4096 || stop >= state.posMax)
        return false;
      if (
        start === "$" &&
        (/\s/.test(state.src[first]) || /\s/.test(state.src[stop - 1]))
      )
        return false;
      if (!silent) {
        const token = state.push("math", "math", 0);
        token.content = state.src.slice(first, stop);
        token.block = start === "$$" || start === "\\[";
      }
      state.pos = stop + end.length;
      return true;
    }
    return false;
  });
  md.renderer.rules.math = (tokens, i) => {
    const token = tokens[i];
    try {
      return window.katex.renderToString(token.content, {
        output: "mathml",
        displayMode: token.block,
        trust: false,
        strict: "error",
        maxExpand: 250,
        maxSize: 12,
      });
    } catch {
      return md.utils.escapeHtml(token.content);
    }
  };
  return (text) => {
    const node = document.createElement("div");
    node.className = "research-text";
    try {
      node.innerHTML = md.render(String(text));
    } catch {
      node.textContent = text;
    }
    return node;
  };
})();

function connectSession(session, experiments = false, manual = false) {
  if (!manual && desktopLaunch.available(session)) return desktopLaunch.manage(session, experiments);
  const dialog = el("dialog", null, "rs-dialog session-pair");
  const body = group("stack");
  const shared = actor.project !== "local";
  const path = "sessions/" + session.id + "/";
  const mode = el("select");
  mode.setAttribute("aria-label", "Connection mode");
  mode.add(new Option("Terminal · macOS or Linux", "terminal"));
  if (shared && session.harness !== "custom")
    mode.add(new Option("Desktop companion · macOS", "companion"));
  const persistent = () => mode.value === "companion";
  const limits = el("small");
  const running = el("p");
  const docker = el("input");
  docker.type = "checkbox";
  docker.checked = experiments || !!session.experiment_connected;
  const allow = el("label", null, "rs-check");
  allow.append(
    docker,
    el("span", "Enable isolated Python experiments with Docker"),
  );
  const autonomy = el("input");
  autonomy.type = "checkbox";
  const permission = el("label", null, "rs-check");
  permission.append(
    autonomy,
    el("span", "Allow autonomous experiments within approved budgets"),
  );
  const setup = group(
    "rs-notice",
    el(
      "span",
      "Start Docker and pull the pinned Python image once. This runner can execute queued scripts for this session.",
    ),
    el(
      "code",
      "docker pull python@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df",
    ),
  );
  const management = el("details");
  management.append(el("summary", "Check status or uninstall"));
  const download = el("a", "Download agent.pyz");
  download.href = "/agent.pyz";
  download.download = "agent.pyz";
  const done = button("Done", () => dialog.close());
  const error = el("p", "", "error");
  const output = el("input");
  output.readOnly = true;
  output.autocomplete = "off";
  output.setAttribute("aria-label", "Private runner key");
  const note = el("small");
  const reveal = group("stack", output, note);
  reveal.hidden = true;
  const issue = button("Generate session key", () => change("key"));
  const revoke = button("Disconnect", () => change("disconnect"), "danger");
  const command = el("code");
  const custom = el("input");
  custom.placeholder = "/absolute/path/to/adapter";
  const quote = (value) => "'" + value.replaceAll("'", "'\\''") + "'";
  const base = [
    "python3 agent.pyz --url",
    quote(location.origin),
    "--session",
    session.id,
  ];
  for (const action of ["status", "uninstall"])
    management.append(el("code", [...base, "--companion", action].join(" ")));
  management.append(
    el(
      "small",
      "Disconnect revokes the session key. Use uninstall on the Mac to remove the login agent.",
    ),
  );
  const copy = button("Copy command", async () => {
    try {
      await navigator.clipboard.writeText(command.textContent);
      copy.textContent = "Copied";
    } catch {
      copy.textContent = "Select to copy";
    }
  });
  function update() {
    const adapter = session.harness === "custom";
    setup.hidden = !docker.checked;
    if (!docker.checked) autonomy.checked = false;
    autonomy.disabled = !docker.checked;
    management.hidden = !persistent();
    running.textContent = persistent()
      ? "Starts at Mac login and reconnects automatically. The session key is stored in your login Keychain. Reinstall with a new key when it expires."
      : "Leave the terminal open to process this session. Close it to stop the runner.";
    limits.textContent = persistent()
      ? "At login · Key valid up to 30 days"
      : "Up to 1 hour or 20 turns";
    issue.textContent = persistent()
      ? "Generate companion key"
      : "Generate session key";
    copy.disabled =
      adapter && (!custom.value.startsWith("/") || /[\r\n]/.test(custom.value));
    copy.textContent = "Copy command";
    command.textContent = copy.disabled
      ? "Enter a trusted executable path."
      : [
          ...base,
          "--harness",
          session.harness,
          "--model",
          quote(session.model),
          ...(adapter ? ["--executable", quote(custom.value)] : []),
          ...(shared ? ["--prompt-token"] : []),
          "--allow-external",
          ...(persistent()
            ? ["--companion install"]
            : ["--watch-seconds 3600 --limit 20 --timeout 180"]),
          ...(docker.checked ? ["--allow-experiments"] : []),
          ...(docker.checked && autonomy.checked ? ["--allow-autonomy"] : []),
        ].join(" ");
  }
  custom.oninput = docker.onchange = autonomy.onchange = update;
  mode.onchange = () => {
    if (
      output.value &&
      !confirm(
        "Switch connection mode? The displayed key will be hidden. You can generate a new one.",
      )
    ) {
      mode.value = persistent() ? "terminal" : "companion";
      return;
    }
    output.value = "";
    reveal.hidden = true;
    update();
  };
  update();
  async function change(action) {
    if (
      action === "disconnect" &&
      !confirm(
        "Disconnect this session’s runner? Any active turn will be interrupted.",
      )
    )
      return;
    if (
      action === "key" &&
      (session.connected || output.value) &&
      !confirm(
        "Replace the current runner key? This disconnects the previous runner.",
      )
    )
      return;
    mode.disabled = issue.disabled = revoke.disabled = done.disabled = true;
    error.textContent = "";
    try {
      const result = await api(
        path + action,
        action === "key" && persistent() ? { persistent: true } : {},
      );
      output.value = result.token || "";
      reveal.hidden = !result.token;
      note.textContent = result.token
        ? "Shown once. Expires " +
          date(result.expires_at) +
          ". Paste only at the hidden terminal prompt."
        : "";
      if (result.token) output.select();
      else toast("Session key revoked");
      await refresh(true);
    } catch (e) {
      error.textContent = e.message;
    } finally {
      mode.disabled = issue.disabled = revoke.disabled = done.disabled = false;
    }
  }
  body.append(
    group("row", el("h2", "Set up a local agent"), done),
    el("strong", session.title + " · " + session.model),
    el(
      "p",
      "This runner can read this session’s conversation and files. Provider usage is billed to your local account.",
    ),
    mode,
    running,
    group("row", download, el("small", "Python 3.11+")),
    el(
      "p",
      session.harness === "custom"
        ? "Use only a trusted local program. It receives a text prompt on stdin and returns text on stdout."
        : "Sign in to " +
            (session.harness === "codex" ? "Codex CLI" : "Claude Code") +
            " locally. Run the command from the download folder. Keep provider credentials on your machine.",
    ),
  );
  if (session.harness === "custom") body.append(custom);
  body.append(allow, permission, setup);
  if (shared) body.append(group("actions", issue, revoke), reveal);
  body.append(command, group("row", copy, limits), management, error);
  dialog.append(body);
  dialog.oncancel = (e) => {
    if (done.disabled) e.preventDefault();
  };
  dialog.onclose = () => {
    output.value = "";
    dialog.remove();
  };
  document.body.append(dialog);
  dialog.showModal();
}
