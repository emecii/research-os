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

function connectSession(session) {
  const dialog = el("dialog", null, "rs-dialog session-pair");
  const body = group("stack");
  const shared = actor.project !== "local";
  const path = "sessions/" + session.id + "/";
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
    copy.disabled =
      adapter && (!custom.value.startsWith("/") || /[\r\n]/.test(custom.value));
    copy.textContent = "Copy command";
    command.textContent = copy.disabled
      ? "Enter a trusted executable path."
      : [
          "python3 agent.pyz --url",
          quote(location.origin),
          "--session",
          session.id,
          "--harness",
          session.harness,
          "--model",
          quote(session.model),
          ...(adapter ? ["--executable", quote(custom.value)] : []),
          ...(shared ? ["--prompt-token"] : []),
          "--allow-external --watch-seconds 3600 --limit 20 --timeout 180",
        ].join(" ");
  }
  custom.oninput = update;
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
    issue.disabled = revoke.disabled = done.disabled = true;
    error.textContent = "";
    try {
      const result = await api(path + action, {});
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
      issue.disabled = revoke.disabled = done.disabled = false;
    }
  }
  body.append(
    group("row", el("h2", "Connect this session"), done),
    el("strong", session.title + " · " + session.model),
    el(
      "p",
      "This runner can read the conversation and files in this session. Its local account covers provider usage. Close the terminal to stop it.",
    ),
    group("row", download, el("small", "Python 3.11+ · macOS or Linux")),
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
  if (shared) body.append(group("actions", issue, revoke), reveal);
  body.append(
    command,
    group("row", copy, el("small", "Up to 1 hour or 20 turns")),
    error,
  );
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
