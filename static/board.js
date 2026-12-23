"use strict";
const $ = (s) => document.querySelector(s);
const labels = {
  all: "All tasks",
  review: "Needs review",
  running: "Running",
  open: "Open",
  accepted: "Accepted",
  cancelled: "Cancelled",
};
const views = {
  sessions: ["Research sessions", "sessions"],
  all: ["Research board", "board"],
  objectives: ["Objectives", "goal"],
  graph: ["Knowledge graph", "graph"],
  store: ["Harness Store", "store"],
  workers: ["Worker network", "cpu"],
  review: ["Review queue", "review"],
  accepted: ["Findings", "book"],
  feed: ["Activity", "pulse"],
};
const paths = {
  sessions: "M4 4h16v13H9l-5 4z M8 9h8 M8 13h5",
  graph:
    "M10 5a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M2 18a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M17 18a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M6 16l5-9m3 0 4 9M7 18h10",
  store:
    "M3 10h18l-2-6H5L3 10zm1 4v6h16v-6M9 20v-6h6v6M3 10a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0",
  goal: "M20 12a8 8 0 1 1-8-8 M16 12a4 4 0 1 1-4-4 M12 12l9-9m-4 0v4h4",
  board: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  review: "M9 4H5v17h14V4h-4 M9 2h6v5H9z M8 14l3 3 5-6",
  book: "M12 6Q8 3 2 4v15q6-1 10 2 4-3 10-2V4q-6-1-10 2v15",
  pulse: "M2 12h5l3-9 4 18 3-9h5",
  plus: "M12 5v14M5 12h14",
  search: "M17 17l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",
  out: "M10 3H3v18h7 M9 12h12m-5-5 5 5-5 5",
  refresh: "M20 10a8 8 0 1 0-1 7 M20 4v6h-6",
  run: "M6 3l15 9-15 9z",
  cpu: "M5 5h14v14H5z M9 9h6v6H9z M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3",
  worker: "M4 5h16v14H4z M8 9l3 3-3 3M14 15h2",
  download: "M12 2v13m-5-5 5 5 5-5 M4 16v5h16v-5",
  sort: "M4 6h12 M4 12h8 M4 18h4 M18 10v10m-4-4 4 4 4-4",
  check: "M4 12l5 5L20 6",
  note: "M4 3h16v14h-9l-6 4v-4H4z M8 8h8M8 12h5",
};
function icon(key, size = 17) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  for (const [k, v] of Object.entries({
    viewBox: "0 0 24 24",
    width: size,
    height: size,
    fill: "none",
    stroke: "currentColor",
    "stroke-width": 1.8,
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
    "aria-hidden": "true",
  }))
    svg.setAttribute(k, v);
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", paths[key]);
  svg.append(path);
  return svg;
}
function el(tag, text, cls) {
  const e = document.createElement(tag);
  if (text != null) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
function group(cls, ...children) {
  const e = el("div", null, cls);
  e.append(...children);
  return e;
}
function button(label, fn, cls, ico) {
  const b = el("button", label, cls);
  b.type = "button";
  b.onclick = fn;
  if (ico) b.prepend(icon(ico));
  return b;
}
function submit(label, cls) {
  const b = el("button", label, cls);
  b.type = "submit";
  return b;
}
function date(at) {
  return new Date(at).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}
const code = (t) => "RES-" + String(t.id).padStart(4, "0");
const badge = (t) => el("span", labels[t.status], "badge " + t.status);
const ref = (t) => el("span", code(t), "ref");
const key = "research-os-token";
let actor,
  token = sessionStorage.getItem(key) || "",
  tasks = [],
  view = research.initialView(),
  selected = Number(new URLSearchParams(location.search).get("task")) || null,
  tab = "Overview",
  latest = true,
  snapshot = "",
  version = 0,
  timer;
const drafts = new Map();
const canWrite = () => actor.role !== "worker",
  lead = () => actor.role === "lead";
function toast(text) {
  $("#toast").textContent = text;
  $("#toast").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => ($("#toast").hidden = true), 3500);
}
async function signOut() {
  sessionStorage.removeItem(key);
  await desktopLaunch.stopAll();
  window.location.reload();
}
async function api(path, body) {
  const headers = {};
  if (token) headers.Authorization = "Bearer " + token;
  if (body) headers["Content-Type"] = "application/json";
  const response = await fetch("/api/" + path, {
    cache: "no-store",
    headers,
    method: body ? "POST" : "GET",
    body: body ? JSON.stringify(body) : undefined,
    redirect: "error",
  });
  if (response.status === 401) {
    if (actor) signOut();
    $("#connecting").hidden = true;
    $("#login").hidden = false;
    $("#token").focus();
    throw new Error(token ? "The token is invalid or expired." : "");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Request failed");
  return data;
}
const macBrowser = !window.webkit?.messageHandlers?.researchOS;
let showMacAfterLogin = false;
if (macBrowser && location.origin === "https://107.170.16.15") {
  fetch("/mac-availability", {cache: "no-store", redirect: "error"})
    .then(r => r.ok && r.json())
    .then(info => { $("#mac-entry").hidden = !info?.available; })
    .catch(() => {});
}
$("#mac-entry").onclick = () => {
  showMacAfterLogin = true;
  $("#mac-hint").hidden = false;
  $("#token").focus();
};
function macGuide() {
  $("#mac-guide .error").textContent = "";
  $("#mac-guide").showModal();
}
$("#mac-close").onclick = () => $("#mac-guide").close();
$("#mac-save").onclick = async () => {
  const save = $("#mac-save");
  save.disabled = true;
  try {
    const res = await fetch("/api/mac-preview", {
      headers: {Authorization: "Bearer " + token}, redirect: "error", cache: "no-store",
    });
    if (!res.ok || res.headers.get("Content-Type") !== "application/zip")
      throw new Error(res.status === 401 ? "Please sign in again." : "Download unavailable. Try the browser instructions above.");
    const link = el("a");
    link.href = URL.createObjectURL(await res.blob());
    link.download = "Research-OS-preview.zip";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  } catch (error) {
    $("#mac-guide .error").textContent = error.message;
  } finally {
    save.disabled = false;
  }
};
async function connect() {
  $("#retry").hidden = true;
  try {
    actor = await api("session");
    if (token) sessionStorage.setItem(key, token);
    $("#project").textContent =
      actor.project === "local" ? "Local workspace" : actor.project;
    $("#person").textContent = actor.name;
    $("#avatar").textContent = actor.name.slice(0, 1).toUpperCase();
    $("#role").textContent =
      { lead: "Lab lead", worker: "Worker", researcher: "Researcher" }[
        actor.role
      ] || actor.role;
    if (!canWrite() && view === "sessions") view = "all";
    $("#logout").hidden = !token;
    $("#create").hidden = !canWrite();
    $("#sample").hidden = !lead();
    $("#app").hidden = false;
    $("#entry").hidden = true;
    $("#token").value = "";
    await refresh(true);
    if (showMacAfterLogin && actor.mac_preview && canWrite()) {
      showMacAfterLogin = false;
      macGuide();
    }
  } catch (e) {
    if (!$("#login").hidden) {
      $("#login .error").textContent = e.message;
      sessionStorage.removeItem(key);
    } else {
      $("#connecting").textContent =
        "The workspace is unavailable. " + e.message;
      $("#retry").hidden = false;
    }
  }
}
async function refresh(force = false) {
  const seq = ++version;
  try {
    const [data, extra] = await Promise.all([
      api("tasks"),
      research.fetchData(view),
    ]);
    if (seq !== version) return;
    const updated = research.update(extra);
    const hash = JSON.stringify(data);
    if (force || updated || hash !== snapshot) {
      tasks = data;
      snapshot = hash;
      render();
    }
    $("#connection").textContent =
      "Live · " +
      (actor.project === "local" ? "Local workspace" : "Lab workspace");
    $("#connection").className = "online";
    $("#failure").hidden = true;
  } catch (e) {
    if (seq !== version) return;
    $("#connection").textContent = "Disconnected";
    $("#connection").className = "";
    $("#failure").hidden = false;
    $("#failure").textContent =
      "Refresh failed. Retrying shortly. " + e.message;
  }
}
const workspaceSwitch = $("#workspace-switch");
function closeNavigation() {
  if (workspaceSwitch.getAttribute("aria-expanded") === "true") {
    workspaceSwitch.setAttribute("aria-expanded", "false");
    workspaceSwitch.focus({ preventScroll: true });
  }
}
workspaceSwitch.onclick = () => {
  workspaceSwitch.setAttribute(
    "aria-expanded",
    String(workspaceSwitch.getAttribute("aria-expanded") !== "true"),
  );
};
$("aside").addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeNavigation();
});
matchMedia("(max-width: 760px)").addEventListener("change", () => {
  workspaceSwitch.setAttribute("aria-expanded", "false");
});
function navigate(next, id = null) {
  closeNavigation();
  view = next;
  const url = new URL(location.href);
  for (const [key, owner] of [
    ["session", "sessions"],
    ["node", "graph"],
    ["harness", "store"],
    ["task", "all"],
  ]) {
    if (view !== owner) url.searchParams.delete(key);
  }
  if (view !== "objectives") url.searchParams.delete("objective");
  if (research.isView(view)) url.searchParams.set("view", view);
  else url.searchParams.delete("view");
  history.replaceState(null, "", url);
  selected = id;
  tab = "Overview";
  $("#search").value = "";
  $("#filter").value = "all";
  render();
  $("#list").scrollTop = 0;
  window.scrollTo(0, 0);
  if (research.isView(view)) refresh(true);
}
function count(status) {
  return tasks.filter((t) => status === "all" || t.status === status).length;
}
function render() {
  const nav = $("#views");
  const focused = [...nav.children].indexOf(document.activeElement);
  workspaceSwitch.replaceChildren(
    icon(views[view][1]),
    el("span", views[view][0]),
  );
  workspaceSwitch.setAttribute(
    "aria-label",
    "Switch workspace view, current view " + views[view][0],
  );
  nav.replaceChildren();
  for (const [id, [label, ico]] of Object.entries(views)) {
    if (id === "sessions" && !canWrite()) continue;
    const b = button(label, () => navigate(id), "", ico);
    b.setAttribute("aria-current", view === id);
    if (id === "review" && count(id)) b.append(el("span", count(id), "count"));
    $("#views").append(b);
  }
  if (focused >= 0) nav.children[focused].focus({ preventScroll: true });
  $("#page-title").textContent = views[view][0];
  const special = research.isView(view);
  $("#new-objective").hidden =
    !lead() || !["all", "objectives", "workers"].includes(view);
  $("#new-objective").className = special ? "primary" : "";
  $("#create").hidden = !canWrite() || special;
  $("#research").hidden = !special;
  if (special) {
    for (const selector of ["#content", "#feed", "#zero"])
      $(selector).hidden = true;
    return research.render(view);
  }
  const available = tasks.filter(
    (t) => view === "all" || view === "feed" || t.status === view,
  );
  $("#feed").hidden = !available.length || view !== "feed";
  $("#content").hidden = !available.length || view === "feed";
  $("#zero").hidden = !!available.length;
  if (!available.length) {
    const [title, hint] = {
      review: [
        "Review queue clear",
        "Submitted findings will appear here when a worker finishes a task.",
      ],
      accepted: [
        "No accepted findings yet",
        "Accepted results and their evidence will appear here.",
      ],
      feed: [
        "No activity yet",
        "Project updates will appear as soon as the first task is posted.",
      ],
    }[view] || [
      "Start with a research question",
      canWrite()
        ? "Post a brief with clear success criteria. A compatible CPU worker can claim it and submit findings for review."
        : "No tasks have been posted to this project yet.",
    ];
    $("#zero h2").textContent = title;
    $("#zero p").textContent = hint;
    const actions = $("#zero .actions");
    actions.replaceChildren();
    if (view !== "all")
      actions.append(button("View research board", () => navigate("all")));
    else if (canWrite()) {
      actions.append(button("Post first task", compose, "primary", "plus"));
      if (lead()) actions.append(button("Run CPU example", runDemo, "", "run"));
    }
    return;
  }
  if (view === "feed") return renderFeed();
  $("#filter").hidden = view !== "all";
  const query = $("#search").value.trim().toLowerCase(),
    filter = $("#filter").value;
  const rows = available.filter(
    (t) =>
      (filter === "all" || t.status === filter) &&
      [
        code(t),
        t.title,
        t.worker,
        t.description,
        t.model,
        t.findings,
        ...t.criteria,
      ]
        .join(" ")
        .toLowerCase()
        .includes(query),
  );
  if (!latest) rows.reverse();
  const current = rows.find((t) => t.id === selected) || rows[0];
  if (selected !== current?.id) tab = "Overview";
  selected = current?.id;
  $("#result-count").textContent =
    rows.length + " task" + (rows.length === 1 ? "" : "s");
  $("#sort").replaceChildren(icon("sort", 14), latest ? "Newest" : "Oldest");
  $("#list").replaceChildren();
  for (const t of rows) {
    const b = button(
      "",
      () => {
        selected = t.id;
        tab = "Overview";
        render();
        focusDetail();
      },
      "task",
    );
    b.setAttribute("aria-current", t.id === selected);
    const at = t.events.at(-1)?.at;
    b.append(
      group("row", ref(t), badge(t)),
      el("strong", t.title),
      group(
        "meta",
        metric(
          t.worker ? "worker" : "cpu",
          t.worker || (t.model === "any" ? "Any model" : t.model),
        ),
        el(
          "time",
          at
            ? new Date(at).toLocaleDateString(undefined, {
                month: "short",
                day: "numeric",
              })
            : "",
        ),
      ),
    );
    $("#list").append(b);
  }
  if (!current) {
    $("#list").append(el("p", "No matching tasks", "empty"));
    $("#detail").replaceChildren(
      el("p", "Try a different search or status filter.", "muted"),
    );
    $("#detail").removeAttribute("data-task");
    return;
  }
  renderDetail(current);
}
function focusDetail() {
  $("#detail").focus({ preventScroll: true });
  if (matchMedia("(max-width:760px)").matches) $("#detail").scrollIntoView();
}
function metric(ico, text) {
  const s = el("span", text);
  s.prepend(icon(ico, 14));
  return s;
}
function eventText(e) {
  return [e.actor, e.kind === "comment" ? "Comment" : null, e.message]
    .filter(Boolean)
    .join(" · ");
}
function renderFeed() {
  const feed = $("#feed");
  feed.replaceChildren();
  const events = tasks
    .flatMap((t) => t.events.map((e) => ({ t, e })))
    .sort((a, b) => b.e.at.localeCompare(a.e.at));
  for (const { t, e } of events) {
    const b = button(
      "",
      () => {
        navigate("all", t.id);
        tab = "Activity";
        renderDetail(t);
        focusDetail();
      },
      "activity",
    );
    b.append(
      ref(t),
      group("", el("strong", eventText(e)), el("small", t.title)),
      el("time", date(e.at)),
    );
    feed.append(b);
  }
}
function report(item) {
  const box = el("section", null, "findings"),
    heading = el("h3", "Findings");
  heading.prepend(icon("book"));
  box.append(heading, el("p", item.findings, "copy"));
  for (const url of item.artifacts || []) {
    if (!/^https?:\/\//i.test(url)) continue;
    const link = el("a", url);
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    box.append(link);
  }
  return box;
}
function renderDetail(t) {
  const detail = $("#detail"),
    hash = JSON.stringify([t, tab]);
  if (detail.dataset.task === hash) return;
  const active = detail.contains(document.activeElement)
    ? document.activeElement
    : null;
  detail.dataset.task = hash;
  const meta = group(
    "meta",
    metric("cpu", "CPU · " + (t.model === "any" ? "Any model" : t.model)),
  );
  if (t.worker) meta.append(metric("worker", t.worker));
  if (t.events[0]) meta.append(el("span", "Posted " + date(t.events[0].at)));
  const tabs = group("tabs");
  for (const name of ["Overview", "Evidence", "Activity"]) {
    const b = button(name, () => {
      tab = name;
      renderDetail(t);
    });
    b.setAttribute("aria-pressed", tab === name);
    tabs.append(b);
  }
  const panel = group("stack");
  detail.replaceChildren(
    group("row", ref(t), badge(t)),
    el("h2", t.title),
    meta,
    tabs,
    panel,
  );
  if (tab === "Evidence") {
    const graphLink = el("a", "Explore evidence ↗", "ref");
    graphLink.href = "?view=graph&node=task:" + t.id;
    panel.append(graphLink);
    return files(t, panel);
  }
  if (tab === "Activity") {
    if (canWrite()) panel.append(noteForm(t, false));
    const list = el("ol", null, "timeline");
    for (const e of [...t.events].reverse()) {
      const li = el("li", eventText(e), "event");
      li.append(el("time", date(e.at)));
      list.append(li);
    }
    panel.append(list);
  } else {
    const diagram = window.campaignView?.(t);
    if (diagram) panel.append(diagram);
    if (t.findings) panel.append(report(t));
    const criteria = el("ul", null, "criteria");
    for (const c of t.criteria) criteria.append(el("li", c));
    const brief = group(
      "stack",
      group(
        "",
        el("h3", "Research instructions"),
        el("p", t.description, "copy"),
      ),
      group("", el("h3", "Success criteria"), criteria),
    );
    panel.append(brief);
    if (t.status === "review" && lead()) panel.append(noteForm(t, true));
    for (const item of (t.submissions || [])
      .slice(0, t.findings ? -1 : undefined)
      .reverse()) {
      const d = el("details");
      d.append(
        el(
          "summary",
          "Earlier submission · " + item.worker + " · " + date(item.at),
        ),
        report(item),
      );
      panel.append(d);
    }
    if (lead() && ["open", "running", "review"].includes(t.status))
      panel.append(
        group(
          "actions",
          button("Cancel task", () => cancelTask(t), "text-btn"),
        ),
      );
  }
  if (
    active?.tagName === "TEXTAREA" &&
    active.id &&
    panel.querySelector("#" + active.id)
  ) {
    const note = panel.querySelector("#" + active.id);
    note.focus({ preventScroll: true });
    note.setSelectionRange(active.selectionStart, active.selectionEnd);
  }
}
function noteForm(t, review) {
  const form = el("form");
  form.id = review ? "review" : "comment";
  const label = el("label", review ? "Review feedback" : "Add a comment");
  const note = el("textarea");
  note.required = true;
  note.maxLength = 4096;
  note.rows = 2;
  note.placeholder = review
    ? "Explain your decision or request a change."
    : "Share an update or ask a question.";
  note.id = form.id + "-" + t.id;
  note.value = drafts.get(note.id) || "";
  note.oninput = () => drafts.set(note.id, note.value);
  label.append(note);
  const error = el("div", "", "error");
  error.setAttribute("role", "alert");
  const ok = submit(review ? "Accept findings" : "Post comment", "primary");
  ok.prepend(icon(review ? "check" : "note"));
  const actions = group("actions");
  if (review) actions.append(submit("Reopen task"));
  actions.append(ok);
  form.append(label, error, actions);
  form.onsubmit = async (e) => {
    e.preventDefault();
    const message = note.value.trim();
    if (!message) return (error.textContent = "Please enter a note.");
    const action = review
      ? e.submitter === ok
        ? "accept"
        : "reopen"
      : "comment";
    for (const b of actions.children) b.disabled = true;
    try {
      await api("tasks/" + t.id + "/" + action, { message });
      drafts.delete(note.id);
      note.value = "";
      if (review) {
        $("#filter").value = "all";
        if (view !== "review") view = "all";
      }
      await refresh(true);
      toast(
        {
          accept: "Findings accepted",
          reopen: "Task reopened",
          comment: "Comment posted",
        }[action],
      );
    } catch (err) {
      error.textContent = err.message;
    } finally {
      for (const b of actions.children) b.disabled = false;
    }
  };
  return form;
}
async function files(t, panel) {
  const path = "tasks/" + t.id + "/files",
    error = el("div", "", "error");
  error.setAttribute("role", "alert");
  const list = group("");
  panel.append(
    group(
      "",
      el("h3", "Evidence files"),
      el(
        "p",
        "Each upload creates a permanent copy. Files are shared with this project.",
        "copy",
      ),
    ),
    error,
    list,
  );
  if (canWrite() && !["accepted", "cancelled"].includes(t.status)) {
    const input = el("input");
    input.type = "file";
    input.required = true;
    const label = el("label", "Attach a file · 350 KiB maximum");
    label.append(input);
    const form = el("form"),
      upload = submit("Upload evidence", "primary");
    form.append(label, group("actions", upload));
    panel.insertBefore(form, error);
    form.onsubmit = async (e) => {
      e.preventDefault();
      const file = input.files[0];
      if (!file || !file.size || file.size > 350 * 1024)
        return (error.textContent = "Choose a nonempty file up to 350 KiB.");
      upload.disabled = true;
      error.textContent = "";
      try {
        const bytes = new Uint8Array(await file.arrayBuffer());
        let raw = "";
        for (let i = 0; i < bytes.length; i += 8192)
          raw += String.fromCharCode(...bytes.subarray(i, i + 8192));
        await api(path, { name: file.name, content: btoa(raw) });
        form.reset();
        toast("Evidence uploaded");
        await load();
        await refresh(true);
      } catch (err) {
        error.textContent = err.message;
      } finally {
        upload.disabled = false;
      }
    };
  }
  async function load() {
    try {
      const items = await api(path);
      list.replaceChildren();
      if (!items.length)
        list.append(el("p", "No files attached yet.", "empty"));
      for (const file of items) {
        const download = button(
          "",
          async () => {
            download.disabled = true;
            try {
              const data = await api(path + "/" + file.id);
              const bytes = Uint8Array.from(atob(data.content), (c) =>
                c.charCodeAt(0),
              );
              const a = el("a");
              a.download = file.name;
              a.href = URL.createObjectURL(
                new Blob([bytes], { type: "application/octet-stream" }),
              );
              a.click();
              setTimeout(() => URL.revokeObjectURL(a.href), 10000);
            } catch (err) {
              error.textContent = err.message;
            } finally {
              download.disabled = false;
            }
          },
          "",
          "download",
        );
        download.setAttribute("aria-label", "Download " + file.name);
        const digest = el("details");
        digest.append(el("summary", "SHA-256"), el("small", file.sha256));
        list.append(
          group(
            "file",
            group(
              "",
              el("strong", file.name),
              el(
                "small",
                file.size + " bytes · " + file.author + " · " + date(file.at),
              ),
            ),
            download,
          ),
          digest,
        );
      }
    } catch (err) {
      error.textContent = err.message;
    }
  }
  await load();
}
function cancelTask(t) {
  const dialog = $("#cancel-dialog"),
    form = $("#cancel-form"),
    error = form.querySelector(".error");
  form.reset();
  error.textContent = "";
  dialog.showModal();
  form.onsubmit = async (e) => {
    e.preventDefault();
    const message = form.querySelector("textarea").value.trim();
    if (!message) return (error.textContent = "Enter a cancellation reason.");
    e.submitter.disabled = true;
    try {
      await api("tasks/" + t.id + "/cancel", { message });
      dialog.close();
      await refresh(true);
      toast("Task cancelled");
    } catch (err) {
      error.textContent = err.message;
    } finally {
      e.submitter.disabled = false;
    }
  };
}
function setRecipe() {
  const immediate = $("#recipe").value === "compare";
  $("#samples").hidden = !immediate;
  for (const el of document.querySelectorAll("#samples textarea"))
    el.disabled = !immediate;
  for (const name of ["description", "criteria", "model"]) {
    const el = $("#new-task").elements.namedItem(name);
    el.disabled = immediate;
    el.closest("label").hidden = immediate;
  }
  $("#new-task button.primary").textContent = immediate
    ? "Run comparison"
    : "Post task";
}
$("#recipe").onchange = setRecipe;
function compose() {
  $("#recipe-label").hidden = !lead();
  setRecipe();
  $("#composer").showModal();
}
async function showTask(task) {
  navigate("all", task.id);
  selected = task.id;
  await refresh(true);
  focusDetail();
}
async function runDemo() {
  if ($("#sample").disabled) return;
  $("#sample").disabled = true;
  try {
    const task = await api("demo", {});
    await showTask(task);
    toast("CPU example ready for review");
  } catch (e) {
    toast(e.message);
  } finally {
    $("#sample").disabled = false;
  }
}
$("#new-task").onsubmit = async (e) => {
  e.preventDefault();
  const form = e.target,
    data = Object.fromEntries(new FormData(form)),
    error = form.querySelector(".error");
  for (const k in data) data[k] = data[k].trim();
  error.textContent = "";
  if (Object.values(data).some((v) => !v))
    return (error.textContent = "Complete all fields.");
  const immediate = $("#recipe").value === "compare";
  if (immediate) {
    for (const name of ["baseline", "candidate"]) {
      const values = data[name].split(/[,\s]+/);
      if (
        values.length < 3 ||
        values.length > 256 ||
        values.some(
          (v) =>
            !/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(v) ||
            Math.abs(Number(v)) > 1e12,
        )
      ) {
        error.textContent =
          "Enter 3–256 numbers per group, with magnitude at most 10¹².";
        return;
      }
      data[name] = values.map(Number);
    }
  } else {
    data.criteria = data.criteria
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
  }
  e.submitter.disabled = true;
  try {
    const task = await api(immediate ? "compare" : "tasks", data);
    $("#composer").close();
    form.reset();
    await showTask(task);
    toast(immediate ? "Comparison ready for review" : "Task posted");
  } catch (err) {
    error.textContent = err.message;
  } finally {
    e.submitter.disabled = false;
  }
};
for (const [id, label] of Object.entries(labels))
  $("#filter").add(new Option(label, id));
for (const [id, ico] of Object.entries({
  refresh: "refresh",
  create: "plus",
  sample: "run",
  logout: "out",
}))
  $("#" + id).prepend(icon(ico));
$(".search").prepend(icon("search", 15));
$("#search").oninput = $("#filter").onchange = render;
$("#sort").onclick = () => {
  latest = !latest;
  render();
  $("#list").scrollTop = 0;
};
$("#refresh").onclick = async () => {
  $("#refresh").disabled = true;
  $("#detail").removeAttribute("data-task");
  await refresh(true);
  $("#refresh").disabled = false;
};
$("#create").onclick = compose;
research.bind();
$("#close").onclick = () => $("#composer").close();
$("#keep").onclick = () => $("#cancel-dialog").close();
$("#sample").onclick = runDemo;
$("#logout").onclick = signOut;
$("#login").onsubmit = async (e) => {
  e.preventDefault();
  token = $("#token").value.trim();
  e.submitter.disabled = true;
  await connect();
  e.submitter.disabled = false;
};
$("#retry").onclick = connect;
document.addEventListener("keydown", (e) => {
  if (
    e.key === "/" &&
    !e.ctrlKey &&
    !e.metaKey &&
    !e.altKey &&
    !e.target.closest("input,textarea,select,dialog") &&
    actor &&
    !$("#content").hidden
  ) {
    e.preventDefault();
    $("#search").focus();
  }
});
connect();
async function autoRefresh() {
  if (actor && !document.hidden) await refresh();
  setTimeout(autoRefresh, view === "sessions" ? 1500 : 5000);
}
setTimeout(autoRefresh, view === "sessions" ? 1500 : 5000);
