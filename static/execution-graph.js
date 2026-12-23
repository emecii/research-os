// Derive stages from handoff IDs, including plans with forward references.
function executionStages(tasks) {
  const remaining = new Map(tasks.slice().sort((a, b) => a.id - b.id).map(h => [h.id, h]));
  const stages = [];
  while (remaining.size) {
    const next = [...remaining.values()].filter(h =>
      h.dependencies.every(d => !remaining.has(d.id)));
    if (!next.length) return [[...tasks]]; // Keep tasks accessible on inconsistent data.
    stages.push(next);
    for (const h of next) remaining.delete(h.id);
  }
  return stages;
}

function executionState(task, people) {
  if (task.contributions.some(c => c.status === "accepted")) return "Accepted";
  if (task.contributions.some(c => c.status === "review")) return "For review";
  if (!task.ready) return "Waiting";
  for (const state of ["running", "queued", "failed", "interrupted", "stopped"])
    if (people.some(p => p.state === state)) return state[0].toUpperCase() + state.slice(1);
  if (people.some(p => p.review === "revise")) return "Changes requested";
  return people.length ? "Taken" : "Not taken";
}

// Resize observation follows the map's lifetime across session refreshes.
customElements.define("research-map", class extends HTMLElement {
  connectedCallback() {
    this.observer = new ResizeObserver(() => this.draw());
    this.observer.observe(this);
    for (const node of this.nodes.values()) this.observer.observe(node);
  }
  disconnectedCallback() { this.observer.disconnect(); }
  draw() {
    const bounds = this.getBoundingClientRect();
    if (!bounds.width) return;
    const stacked = getComputedStyle(this).flexDirection === "column";
    const boxes = new Map([...this.nodes].map(([id, n]) => [id, n.getBoundingClientRect()]));
    for (const { from, to, line } of this.edges) {
      const a = boxes.get(from), b = boxes.get(to);
      const y = a.top + a.height / 2 - bounds.top;
      const v = b.top + b.height / 2 - bounds.top;
      const x = (stacked ? a.left : a.right) - bounds.left;
      const u = b.left - bounds.left;
      const mid = (x + u) / 2;
      // Leave a clear channel above intermediate stages for long edges.
      const path = stacked
        ? `M${x} ${y} H8 V${v} H${u - 5}`
        : u - x > 80
          ? `M${x} ${y} h16 V7 H${u - 16} V${v} H${u - 5}`
          : `M${x} ${y} C${mid} ${y} ${mid} ${v} ${u - 5} ${v}`;
      line.setAttribute("d", path + ` M${u - 8} ${v - 3} l4 3 -4 3`);
    }
  }
  highlight(id) {
    for (const edge of this.edges)
      edge.line.classList.toggle("connected", edge.from === id || edge.to === id);
  }
});

function executionGraph(session, tasks, inspect) {
  const panel = el("details", null, "rs-execution");
  panel.dataset.session = session.id;
  panel.open = tasks.length > 1;
  const summary = el("summary");
  summary.dataset.rsAction = "graph-toggle";
  const map = el("research-map");
  map.nodes = new Map();
  map.edges = [];
  const svg = tag => document.createElementNS("http://www.w3.org/2000/svg", tag);
  const links = svg("svg");
  links.setAttribute("aria-hidden", "true");
  map.append(links);
  const stages = executionStages(tasks);
  if (stages.length === 1) map.classList.add("independent");
  let accepted = 0;
  for (const stage of stages) {
    const column = group("rs-stage");
    for (const task of stage) {
      const people = task.progress.filter(p => !p.own_copy);
      const state = executionState(task, people);
      if (state === "Accepted") accepted++;
      const person = task.assignee || people.map(p => p.name).join(", ") || "Open to project";
      const after = task.dependencies.map(d => "#" + d.id).join(", ");
      const node = button("", () => inspect(task), "rs-task-node");
      node.dataset.rsAction = "task-" + task.id;
      node.dataset.state = state;
      node.title = task.title;
      node.setAttribute("aria-label", "Open task #" + task.id + " · " + task.title +
        " · " + state + " · " + person + (after ? " · After " + after : ""));
      node.append(group("rs-node-state", el("span", "#" + task.id), el("span", state)),
        el("strong", task.title), el("small", person));
      if (after) node.append(el("small", "After " + after));
      node.onfocus = node.onmouseenter = () => map.highlight(task.id);
      node.onblur = node.onmouseleave = () => map.highlight(null);
      map.nodes.set(task.id, node);
      column.append(node);
    }
    map.append(column);
  }
  for (const task of tasks) for (const dep of task.dependencies) {
    if (!map.nodes.has(dep.id)) continue;
    const line = svg("path");
    if (dep.accepted) line.classList.add("accepted");
    map.edges.push({ from: dep.id, to: task.id, line });
    links.append(line);
  }
  const progress = el("progress");
  progress.max = tasks.length;
  progress.value = accepted;
  progress.setAttribute("aria-label", "Accepted tasks");
  summary.append(el("strong", "Execution graph"), progress,
    el("span", accepted + " of " + tasks.length + " accepted"));
  panel.append(summary, group("rs-map-scroll", map));
  return panel;
}
