function synthesisOption() {
  const label = el("label", null, "rs-synthesis-option");
  const input = el("input");
  input.type = "checkbox";
  label.append(input, group("", el("strong", "Automatically synthesize accepted findings"),
    el("small", "After you accept a result for every task, your session agent uses one turn to write a report. It receives task briefs and the first accepted submission per task, including attached evidence.")));
  return label;
}

function openSynthesis(batch, reply) {
  const dialog = el("dialog", null, "rs-synthesis-dialog");
  dialog.setAttribute("aria-label", "Final synthesis");
  const download = button("Download Markdown", () => {
    const link = el("a");
    link.href = URL.createObjectURL(new Blob([reply.text], {type:"text/markdown;charset=utf-8"}));
    link.download = "synthesis-" + batch.id + ".md";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }, "secondary");
  dialog.append(group("rs-synthesis-row", el("strong", "Final synthesis"), download,
    button("Close", () => dialog.close(), "secondary")),
    el("small", "Accepted sources · " + batch.tasks.map(id => "Task #" + id + " / contribution #" + batch.accepted[id]).join(" · ")),
    renderResearchText(reply.text));
  dialog.onclose = () => dialog.remove();
  document.body.append(dialog);
  dialog.showModal();
}

function synthesisPanel(s) {
  const panel = group("rs-syntheses");
  for (const batch of [...(s.syntheses || [])].reverse()) {
    const reply = s.messages.find(m => m.id === batch.reply_id && m.report_for === batch.id);
    const count = Object.keys(batch.accepted).length;
    const current = s.messages.at(-1)?.id === batch.request_id;
    let status = count + " of " + batch.tasks.length + " accepted";
    if (batch.cancelled) status = "Automatic synthesis off";
    else if (reply) status = "Report ready";
    else if (batch.request_id) status = !current ? "Interrupted" :
      ({queued: s.connected ? "Queued" : "Queued · Connect your session agent",
        running:"Writing report", failed:"Failed · Retry in conversation",
        stopped:"Stopped"})[s.status] || "Interrupted";
    const row = group("rs-synthesis-row", el("strong", "Final synthesis · Plan #" + batch.id), el("span", status));
    if (reply) row.append(button("View report", () => openSynthesis(batch, reply), "secondary"));
    else if (!batch.request_id && !batch.cancelled) row.append(button("Turn off", async () => {
      try {
        await api("sessions/" + s.id + "/cancel-synthesis", {id:batch.id});
        await refresh(true);
      } catch (error) { toast(error.message); }
    }, "secondary"));
    panel.append(row);
  }
  panel.hidden = !panel.childElementCount;
  return panel;
}
