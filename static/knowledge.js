"use strict";
const knowledgeGraph = (() => {
  const kinds = {
    objective: ["Objective", "#146954", "#e3f4eb"],
    task: ["Task", "#306987", "#e8f4f8"],
    step: ["Step", "#555cac", "#eff0ff"],
    finding: ["Finding", "#176980", "#e6f4f7"],
    verification: ["Verification", "#427424", "#eaf4dd"],
    claim: ["Claim", "#994e22", "#fff1de"],
    artifact: ["File", "#7e508f", "#f5ecf9"],
    paper: ["Paper", "#865129", "#fff2db"],
    harness: ["Harness", "#784a97", "#f6ebff"],
  };
  const relationships = [
    "supports",
    "contradicts",
    "extends",
    "replicates",
    "depends_on",
    "supersedes",
    "related_to",
  ];
  let focus = new URLSearchParams(location.search).get("node"),
    term = "",
    filter = "",
    listMode = false;
  let nodes, byId, edges, host;
  const nice = (s) => String(s || "").replaceAll("_", " ");
  const kind = (n) => kinds[n.kind] || [nice(n.kind), "#46646a", "#edf2f3"];
  const short = (s, n) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
  const touch = (e) => e.source === focus || e.target === focus;
  const link = (label, url) => {
    const a = el("a", label);
    a.href = url;
    return a;
  };
  function pick(id, clear = true) {
    if (!byId.has(id)) return;
    focus = id;
    if (clear) {
      filter = term = "";
      listMode = false;
    }
    const url = new URL(location.href);
    url.searchParams.set("node", id);
    history.replaceState(null, "", url);
    paint();
    if (matchMedia("(max-width:760px)").matches)
      host.querySelector(".kg-detail")?.scrollIntoView();
  }
  function chooser(entries) {
    const select = el("select");
    entries.forEach(([value, label]) => select.add(new Option(label, value)));
    return select;
  }
  function edit(action, edge = null) {
    const origin = byId.get(focus);
    const modal = el("dialog", null, "kg-modal");
    const form = el("form", null, "stack");
    const labels = {
      claim: "Add a claim",
      link: "Link evidence",
      retract: "Retract link",
    };
    const error = el("p", null, "error");
    form.append(el("h2", labels[action]));
    function input(name, title, field, limit) {
      const label = el("label", title);
      field.name = name;
      field.required = true;
      if (limit) field.maxLength = limit;
      label.append(field);
      form.append(label);
      return field;
    }
    if (action === "claim") {
      input("title", "Claim", el("input"), 180);
      input(
        "body",
        "Evidence, scope and limitations",
        el("textarea"),
        4000,
      ).rows = 5;
      form.append(
        el(
          "small",
          "Manual claims remain labeled as assertions. Link them to supporting or conflicting evidence after saving.",
        ),
      );
    } else {
      if (action === "link") {
        form.append(el("p", origin.title, "kg-note"));
        input(
          "kind",
          "Relationship",
          chooser(relationships.map((k) => [k, nice(k)])),
        );
        const options = nodes.filter((n) => n.id !== origin.id);
        const search = el("input");
        search.placeholder = "Filter targets by title or ID";
        search.type = "search";
        const target = input("target", "Target record", chooser([]));
        target.before(search);
        search.oninput = () => {
          target.replaceChildren();
          for (const n of options.filter((n) =>
            (n.title + " " + n.id)
              .toLowerCase()
              .includes(search.value.toLowerCase()),
          )) {
            target.add(
              new Option(
                kind(n)[0] + " · " + short(n.title, 95) + " (" + n.id + ")",
                n.id,
              ),
            );
          }
        };
        search.oninput();
      } else
        form.append(
          el(
            "p",
            byId.get(edge.source).title +
              " → " +
              nice(edge.kind) +
              " → " +
              byId.get(edge.target).title,
          ),
        );
      input(
        "note",
        action === "link"
          ? "Evidence for this relationship"
          : "Reason for retraction",
        el("textarea"),
        1200,
      ).rows = 3;
    }
    const save = submit(
      labels[action],
      action === "retract" ? "danger" : "primary",
    );
    form.append(
      error,
      group(
        "row",
        button("Cancel", () => modal.close()),
        save,
      ),
    );
    form.onsubmit = async (ev) => {
      ev.preventDefault();
      save.disabled = true;
      const data = Object.fromEntries(new FormData(form));
      if (action === "link") data.source = origin.id;
      try {
        const route =
          action === "claim"
            ? "claims"
            : action === "link"
              ? "links"
              : "links/" + encodeURIComponent(edge.id) + "/retract";
        const result = await api("knowledge/" + route, data);
        if (action === "claim") {
          focus = result.id;
          term = filter = "";
          listMode = false;
        }
        modal.close();
        await refresh(true);
        if (action === "claim") pick(result.id);
        toast(
          action === "claim"
            ? "Claim added"
            : action === "link"
              ? "Evidence linked"
              : "Link retracted",
        );
      } catch (e) {
        error.textContent = e.message;
      } finally {
        save.disabled = false;
      }
    };
    modal.append(form);
    document.body.append(modal);
    modal.onclose = () => modal.remove();
    modal.showModal();
  }
  function diagram(current, related) {
    const box = group("kg-map");
    const shown = [];
    for (const e of related) {
      const id = e.source === current.id ? e.target : e.source;
      if (!shown.some((x) => x.id === id) && byId.has(id))
        shown.push({ id, e });
    }
    const limit = 8,
      count = Math.min(limit, shown.length);
    const height = Math.max(396, Math.ceil(count / 2) * 126 + 30);
    function svg(parent, tag, props, text) {
      const item = document.createElementNS("http://www.w3.org/2000/svg", tag);
      for (const [k, v] of Object.entries(props)) item.setAttribute(k, v);
      if (text !== undefined) item.textContent = text;
      parent.append(item);
      return item;
    }
    const canvas = svg(box, "svg", {
      viewBox: "0 0 820 " + height,
      role: "group",
      "aria-label": "Connections for " + current.title,
    });
    const defs = svg(canvas, "defs", {});
    for (const [id, color] of [
      ["normal", "#88a69f"],
      ["conflict", "#c7653d"],
    ]) {
      const marker = svg(defs, "marker", {
        id: "arrow-" + id,
        viewBox: "0 0 10 10",
        refX: 9,
        refY: 5,
        markerWidth: 6,
        markerHeight: 6,
        orient: "auto-start-reverse",
      });
      svg(marker, "path", { d: "M0 0 L10 5 L0 10 Z", fill: color });
    }
    const spots = shown.slice(0, limit).map(({ id, e }, i) => {
      const side = i % 2 ? 1 : -1;
      const n = side === 1 ? Math.floor(count / 2) : Math.ceil(count / 2);
      const y = height / 2 + (Math.floor(i / 2) - (n - 1) / 2) * 126;
      const x = 410 + side * 292,
        start = 410 + side * 103,
        end = x - side * 96;
      const bad = e.kind === "contradicts",
        incoming = e.target === current.id;
      const path = svg(canvas, "path", {
        stroke: bad ? "#c7653d" : "#88a69f",
        "stroke-width": 1.8,
        fill: "none",
        [incoming ? "marker-start" : "marker-end"]:
          "url(#arrow-" + (bad ? "conflict" : "normal") + ")",
      });
      path.setAttribute(
        "d",
        "M" +
          start +
          " " +
          height / 2 +
          " C" +
          (start + side * 53) +
          " " +
          height / 2 +
          " " +
          (end - side * 53) +
          " " +
          y +
          " " +
          end +
          " " +
          y,
      );
      return { x, y, id, e };
    });
    function card(n, x, y, selected, edge) {
      const w = selected ? 206 : 190,
        h = selected ? 110 : 84;
      const [label, c] = kind(n);
      const g = svg(canvas, "g", {
        transform: "translate(" + x + "," + y + ")",
        class: selected ? "kg-core" : "kg-node",
        "aria-label": label + " · " + n.title,
      });
      if (!selected) {
        g.setAttribute("tabindex", 0);
        g.setAttribute("role", "button");
        g.onclick = () => pick(n.id);
        g.onkeydown = (e) => {
          if (["Enter", " "].includes(e.key)) {
            e.preventDefault();
            pick(n.id);
          }
        };
      }
      svg(g, "title", {}, n.title);
      svg(g, "rect", {
        x: -w / 2,
        y: -h / 2,
        width: w,
        height: h,
        rx: 12,
        fill: selected ? "#163f3c" : "white",
        stroke: selected ? "#163f3c" : "#c8d9d4",
      });
      svg(g, "circle", {
        cx: -w / 2 + 18,
        cy: -h / 2 + 19,
        r: 5,
        fill: selected ? "#aff0cd" : c,
      });
      svg(
        g,
        "text",
        {
          x: -w / 2 + 30,
          y: -h / 2 + 23,
          fill: selected ? "#aff0cd" : c,
          "font-size": 12,
          "font-weight": 650,
        },
        label.toUpperCase(),
      );
      const words = n.title.split(/\s+/),
        lines = [];
      for (let word of words) {
        const last = lines.length - 1;
        if (last >= 0 && lines[last].length + word.length < 21)
          lines[last] += " " + word;
        else lines.push(short(word, 20));
      }
      const max = selected ? 3 : 2;
      lines
        .slice(0, max)
        .forEach((line, j) =>
          svg(
            g,
            "text",
            {
              x: -w / 2 + 13,
              y: -h / 2 + 46 + j * 18,
              fill: selected ? "white" : "#1e393c",
              "font-size": 14,
              "font-weight": 550,
            },
            j === max - 1 && lines.length > max ? short(line + "…", 21) : line,
          ),
        );
      if (edge)
        svg(
          g,
          "text",
          {
            x: 0,
            y: 60,
            "text-anchor": "middle",
            fill: edge.kind === "contradicts" ? "#a24428" : "#49645e",
            "font-size": 13,
          },
          nice(edge.kind),
        );
    }
    for (const p of spots) card(byId.get(p.id), p.x, p.y, false, p.e);
    card(current, 410, height / 2, true);
    if (!count)
      box.append(
        el("p", "No connections yet. Add a link to another record.", "empty"),
      );
    if (shown.length > limit)
      box.append(
        el(
          "small",
          "Showing 8 neighbors. All connections are listed in the inspector.",
        ),
      );
    return box;
  }
  function inspect(n, related) {
    const info = group(
      "surface kg-detail stack",
      group(
        "row",
        el("span", kind(n)[0], "ref"),
        el("span", nice(n.status), "kg-status"),
      ),
      el("h2", n.title),
    );
    if (n.author || n.at)
      info.append(
        el(
          "small",
          [n.author, n.at ? date(n.at) : ""].filter(Boolean).join(" · "),
        ),
      );
    if (n.body) info.append(el("p", n.body, "copy kg-body"));
    const links = group("actions");
    if (n.objective_id)
      links.append(
        link(
          "Open objective ↗",
          "?view=objectives&objective=" + n.objective_id,
        ),
      );
    if (n.task_id) links.append(link("Open task ↗", "?task=" + n.task_id));
    if (n.harness_id)
      links.append(
        link("View harness ↗", "?view=store&harness=" + n.harness_id),
      );
    if (n.url && /^https?:\/\//i.test(n.url)) {
      const a = link("View source ↗", n.url);
      a.rel = "noreferrer noopener";
      a.target = "_blank";
      links.append(a);
    }
    if (links.childElementCount) info.append(links);
    const actions = group("actions");
    if (canWrite() && nodes.length > 1)
      actions.append(button("Link evidence", () => edit("link"), "", "plus"));
    if (lead() && n.body)
      actions.append(
        button("Use in objective", () => window.useKnowledge(n), "primary"),
      );
    info.append(actions, el("h3", "Connections · " + related.length));
    for (const e of related) {
      const incoming = e.target === n.id,
        neighbor = byId.get(incoming ? e.source : e.target);
      if (!neighbor) continue;
      const line = group(
        "kg-connection",
        el(
          "span",
          (incoming ? "← " : "→ ") +
            nice(e.kind) +
            (e.manual ? " · " + e.author : ""),
          "ref",
        ),
        button(neighbor.title, () => pick(neighbor.id), "text-btn"),
      );
      if (e.kind === "contradicts") line.classList.add("kg-conflict");
      if (e.note) line.append(el("small", e.note));
      if (e.manual && e.can_retract)
        line.append(button("Retract", () => edit("retract", e), "text-btn"));
      info.append(line);
    }
    return info;
  }
  function paint() {
    const search = el("input");
    search.type = "search";
    search.placeholder = "Search records and evidence";
    search.setAttribute("aria-label", search.placeholder);
    search.value = term;
    const available = [...new Set(nodes.map((n) => n.kind))].sort();
    const select = chooser([
      ["", "All types"],
      ...available.map((k) => [k, kind({ kind: k })[0]]),
    ]);
    select.value = filter;
    select.setAttribute("aria-label", "Record type");
    const bar = group(
      "kg-tools",
      group("search", icon("search"), search),
      select,
    );
    if (canWrite())
      bar.append(button("Add claim", () => edit("claim"), "primary", "plus"));

    const canvas = group("kg-layout");
    function draw() {
      const subset = nodes.filter(
        (n) =>
          (!filter || filter === n.kind) &&
          [n.title, n.body, n.id, n.status, n.author]
            .join(" ")
            .toLowerCase()
            .includes(term.toLowerCase().trim()),
      );
      const current =
        byId.get(focus) ||
        nodes.find((n) => n.kind === "objective") ||
        nodes[0];
      if (!current) {
        canvas.replaceChildren(
          group(
            "surface empty",
            el("h2", "Build your evidence history"),
            el(
              "p",
              "Post a research objective or add a claim to start connecting findings.",
            ),
          ),
        );
        return;
      }
      focus = current.id;
      const related = edges
        .filter(touch)
        .sort((a, b) => Number(b.manual) - Number(a.manual));
      const toggle = button(
        listMode || term || filter ? "Show graph" : "Browse records",
        () => {
          listMode = !(listMode || term || filter);
          term = filter = "";
          paint();
        },
      );
      const panel = group(
        "surface kg-panel",
        group(
          "row",
          el("strong", nodes.length + " records · " + edges.length + " links"),
          toggle,
        ),
      );
      if (term || filter || listMode) {
        const rows = group("kg-results");
        for (const n of subset) {
          const row = button("", () => pick(n.id), "kg-result");
          row.append(
            el("span", kind(n)[0], "ref"),
            el("span", n.title),
            el("small", nice(n.status)),
          );
          rows.append(row);
        }
        panel.append(el("small", subset.length + " matching records"), rows);
        if (!subset.length)
          panel.append(el("p", "No records match these filters.", "empty"));
      } else {
        panel.append(
          diagram(current, related),
          el(
            "p",
            "Select a connected record to follow its evidence. Arrows show the direction of each relationship.",
            "kg-tip",
          ),
        );
        const choices = group("kg-roots", el("h3", "Research threads"));
        for (const n of nodes
          .filter((n) => ["objective", "task", "claim"].includes(n.kind))
          .slice(0, 8)) {
          const entry = button("", () => pick(n.id), "kg-result");
          entry.append(
            el("span", kind(n)[0], "ref"),
            el("span", n.title),
            el("small", nice(n.status)),
          );
          entry.setAttribute("aria-current", n.id === focus);
          choices.append(entry);
        }
        if (choices.childElementCount > 1) panel.append(choices);
      }
      canvas.replaceChildren(panel, inspect(current, related));
    }
    search.oninput = () => {
      term = search.value;
      draw();
    };
    select.onchange = () => {
      filter = select.value;
      draw();
    };
    const conflicts = edges.filter((e) => e.kind === "contradicts");
    const work = group("kg-work", bar);
    if (conflicts.length) {
      const entry = el("details", null, "surface kg-disputes");
      entry.append(
        el(
          "summary",
          conflicts.length +
            " conflicting relationship" +
            (conflicts.length === 1 ? "" : "s") +
            " to inspect",
        ),
      );
      for (const e of conflicts) {
        const a = byId.get(e.source),
          b = byId.get(e.target);
        if (!a || !b) continue;
        entry.append(
          group(
            "kg-connection",
            button(
              short(a.title, 90) + " → " + short(b.title, 90),
              () => pick(a.id),
              "text-btn",
            ),
            el("p", e.note),
            el("small", e.author + " · " + date(e.at)),
          ),
        );
      }
      work.append(entry);
    }
    work.append(canvas);
    host.replaceChildren(work);
    draw();
  }
  return {
    render(container, data) {
      host = container;
      nodes = [...data.nodes].sort((a, b) => b.at.localeCompare(a.at));
      edges = data.edges;
      byId = new Map(nodes.map((n) => [n.id, n]));
      paint();
    },
  };
})();
