"use strict";

const $ = (selector) => document.querySelector(selector);
const labels = {
  all: "All tasks",
  open: "Open",
  running: "Running",
  review: "Needs review",
  accepted: "Accepted",
};
let tasks = [],
  filter = "all",
  selected = null,
  snapshot = "",
  request = 0;

// Treat everything supplied by a worker as plain text, including Markdown.
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function row(...nodes) {
  const line = el("div", null, "row");
  line.append(...nodes);
  return line;
}
function taskHeader(t) {
  return row(
    el("span", "RES-" + String(t.id).padStart(4, "0"), "ref"),
    el("span", labels[t.status], "badge " + t.status),
  );
}
function date(at) {
  return new Date(at).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}
async function api(path, body) {
  const response = await fetch(
    "/api/tasks" + path,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : { cache: "no-store" },
  );
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Request failed");
  return data;
}

function render() {
  const empty = tasks.length === 0;
  $("#board").hidden = empty;
  $("#welcome").hidden = !empty;
  $("#filters").hidden = empty;
  $("#filters").replaceChildren();
  for (const [key, label] of Object.entries(labels)) {
    const count = tasks.filter((t) => key === "all" || t.status === key).length;
    const button = el("button", label);
    button.append(el("span", count, "count"));
    button.setAttribute("aria-pressed", key === filter);
    button.onclick = () => {
      filter = key;
      render();
    };
    $("#filters").append(button);
  }
  const query = $("#search").value.trim().toLowerCase();
  const visible = tasks.filter(
    (t) =>
      (filter === "all" || t.status === filter) &&
      [
        t.title,
        t.description,
        t.worker,
        t.model,
        "RES-" + String(t.id).padStart(4, "0"),
      ]
        .join(" ")
        .toLowerCase()
        .includes(query),
  );
  const current = visible.find((t) => t.id === selected) || visible[0];
  selected = current?.id;
  $("#list").replaceChildren();
  for (const task of visible) {
    const button = el("button", null, "task");
    button.append(
      taskHeader(task),
      el("strong", task.title),
      el(
        "span",
        task.worker || (task.model === "any" ? "Any model" : task.model),
        "meta",
      ),
    );
    button.setAttribute("aria-current", task.id === selected);
    button.onclick = () => {
      selected = task.id;
      render();
      $("#detail").focus({ preventScroll: true });
      if (matchMedia("(max-width:750px)").matches)
        $("#detail").scrollIntoView();
    };
    $("#list").append(button);
  }
  if (!current) {
    $("#list").append(el("p", "No matching tasks", "empty"));
    $("#detail").replaceChildren(
      el("p", "Change the filter or search to show more tasks.", "muted"),
    );
    $("#detail").removeAttribute("data-task");
    return;
  }
  renderDetails(current);
}

function report(data) {
  const block = el("section", null, "findings");
  block.append(el("h3", "Findings"), el("p", data.findings, "copy"));
  if (data.artifacts?.length) block.append(el("h3", "Artifacts"));
  for (const url of data.artifacts || []) {
    if (!/^https?:\/\//i.test(url)) continue;
    const link = el("a", url);
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    const line = el("p");
    line.append(link);
    block.append(line);
  }
  return block;
}

function renderDetails(t) {
  const detail = $("#detail");
  const key = JSON.stringify(t);
  if (detail.dataset.task === key) return;
  detail.dataset.task = key;
  const metadata = el("div", null, "meta");
  metadata.append(
    el("span", "CPU"),
    el("span", "Required model · " + t.model),
    el("span", t.worker ? "Worker · " + t.worker : "Awaiting worker"),
  );
  const list = el("ul", null, "criteria");
  for (const criterion of t.criteria) list.append(el("li", criterion));
  detail.replaceChildren(
    taskHeader(t),
    el("h2", t.title),
    metadata,
    el("h3", "Research instructions"),
    el("p", t.description, "copy"),
    el("h3", "Success criteria"),
    list,
  );
  if (t.findings) detail.append(report(t));
  if (t.status === "review") detail.append(reviewForm(t.id));
  const history = (t.submissions || []).slice(0, t.findings ? -1 : undefined);
  for (const item of history.reverse()) {
    const prior = el("details");
    prior.append(
      el(
        "summary",
        "Earlier submission · " + item.worker + " · " + date(item.at),
      ),
      report(item),
    );
    detail.append(prior);
  }
  const timeline = el("section", null, "timeline");
  const events = el("ol");
  for (const event of [...t.events].reverse()) {
    const item = el("li", event.message, "event");
    item.append(el("time", date(event.at)));
    events.append(item);
  }
  timeline.append(el("h3", "Activity"), events);
  detail.append(timeline);
}

function reviewForm(id) {
  const form = el("form");
  form.id = "review";
  const label = el("label", "Review feedback");
  const note = el("textarea");
  note.required = true;
  note.maxLength = 4096;
  note.placeholder =
    "Explain your decision or what the next run should change.";
  label.append(note);
  const error = el("p", "", "error");
  error.setAttribute("role", "alert");
  const reopen = el("button", "Reopen task", "secondary");
  const accept = el("button", "Accept findings", "primary");
  form.append(label, error, row(reopen, accept));
  form.onsubmit = async (event) => {
    event.preventDefault();
    if (!note.value.trim()) return (error.textContent = "Enter your feedback.");
    accept.disabled = reopen.disabled = true;
    try {
      await api(
        "/" + id + (event.submitter === accept ? "/accept" : "/reopen"),
        { message: note.value.trim() },
      );
      filter = "all";
      await refresh(true);
    } catch (e) {
      error.textContent = e.message;
    } finally {
      accept.disabled = reopen.disabled = false;
    }
  };
  return form;
}

async function refresh(force = false) {
  const seq = ++request;
  try {
    const result = await api("");
    if (seq !== request) return;
    const next = JSON.stringify(result);
    if (force || snapshot !== next) {
      tasks = result;
      render();
      snapshot = next;
    }
    $("#connection").textContent = "Local workspace";
    $("#connection").className = "online";
    $("#failure").hidden = true;
  } catch (e) {
    if (seq !== request) return;
    $("#connection").textContent = "Disconnected";
    $("#connection").className = "";
    $("#failure").hidden = false;
    $("#failure").textContent =
      "Unable to refresh the board. Retrying shortly. " + e.message;
  }
}

$("#search").oninput = render;
$("#create").onclick = $("#first").onclick = () => $("#composer").showModal();
$("#close").onclick = () => $("#composer").close();
$("#new-task").onsubmit = async (event) => {
  event.preventDefault();
  const form = event.target;
  const data = Object.fromEntries(new FormData(form));
  for (const field in data) data[field] = data[field].trim();
  const error = form.querySelector(".error");
  error.textContent = "";
  if (Object.values(data).some((value) => !value))
    return (error.textContent = "Complete all fields.");
  data.criteria = data.criteria
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
  event.submitter.disabled = true;
  try {
    const task = await api("", data);
    selected = task.id;
    filter = "all";
    $("#search").value = "";
    $("#composer").close();
    form.reset();
    await refresh(true);
    $("#list").scrollTop = 0;
  } catch (e) {
    error.textContent = e.message;
  } finally {
    event.submitter.disabled = false;
  }
};
refresh();
setInterval(() => {
  if (!document.hidden) refresh();
}, 5000);
