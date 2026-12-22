"use strict";
const harnessStore = (() => {
  let rows = [],
    filter = "all",
    term = "",
    panel,
    popup,
    activeId;
  const choices = [
    ["all", "All harnesses"],
    ["installed", "Installed"],
    ["pending", "Awaiting review"],
    ["revoked", "Revoked"],
  ];
  const state = {
    approved: "Approved",
    pending: "Awaiting review",
    revoked: "Revoked",
  };
  const compare = (a, b) =>
    b.version.localeCompare(a.version, "en", { numeric: true });
  const releases = (row) =>
    rows.filter((v) => v.slug === row.slug).sort(compare);
  const badge = (row) =>
    el(
      "span",
      row.installed ? "Installed" : state[row.status],
      "badge " +
        (row.status === "approved"
          ? "accepted"
          : row.status === "pending"
            ? "review"
            : "cancelled"),
    );

  // A distinct illustration for each recipe family. The artwork contains no study data.
  function art(row) {
    const k = row.builtin
      ? /outlier/i.test(row.title)
        ? 0
        : /profil/i.test(row.title)
          ? 1
          : 2
      : row.literature_query
        ? 3
        : row.model === "cpu"
          ? 4
          : 5;
    const wrap = group("hs-art hs-art-" + k);
    const svg = (parent, tag, attrs) => {
      const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
      for (const [key, value] of Object.entries(attrs))
        node.setAttribute(key, value);
      parent.append(node);
      return node;
    };
    const frame = svg(wrap, "svg", {
      viewBox: "0 0 330 128",
      "aria-hidden": "true",
      fill: "none",
      stroke: "currentColor",
    });
    for (let i = 0; i < 12; i++) {
      const t = i / 11;
      if (k === 0) {
        svg(frame, "path", {
          d:
            "M-20 " +
            (98 + i * 2) +
            " Q75 " +
            (137 - i * 6) +
            " 130 " +
            (75 - i * 2) +
            " T225 " +
            (84 + i * 2) +
            " T360 " +
            (46 + i * 3),
          opacity: 0.26 + t * 0.45,
        });
      } else if (k === 1) {
        svg(frame, "ellipse", {
          cx: 108 + i * 10,
          cy: 63,
          rx: 47,
          ry: 28 + 22 * Math.sin(t * Math.PI),
          transform: "rotate(-28 " + (108 + i * 10) + " 63)",
          opacity: 0.38 + t * 0.52,
        });
      } else if (k === 2) {
        for (const [x, angle] of [
          [115, 28],
          [212, -28],
        ])
          svg(frame, "ellipse", {
            cx: x,
            cy: 64,
            rx: 76 - i * 3.6,
            ry: 46 - i * 2.3,
            transform: "rotate(" + angle + " " + x + " 64)",
            opacity: 0.82 - 0.04 * i,
          });
      } else if (k === 3) {
        svg(frame, "path", {
          d: "M100 " + (33 + 4 * i) + "l66 -18 66 18 -66 18z",
          opacity: 0.34 + 0.05 * i,
        });
      } else if (k === 4) {
        svg(frame, "path", {
          d:
            "M-30 " +
            (55 + i * 5) +
            " Q110 " +
            (188 - i * 13) +
            " 163 64 T360 " +
            (68 - i * 5),
          opacity: 0.55,
        });
      } else {
        svg(frame, "ellipse", {
          cx: 165,
          cy: 64,
          rx: 97,
          ry: 28,
          transform: "rotate(" + (i * 6 - 33) + " 165 64)",
          opacity: 0.55,
        });
      }
    }
    if (k === 0) {
      svg(frame, "path", { d: "M229 28v47", "stroke-dasharray": "3 3" });
      svg(frame, "circle", { cx: 229, cy: 24, r: 12, opacity: 0.5 });
      svg(frame, "circle", { cx: 229, cy: 24, r: 6, fill: "currentColor" });
    }
    return wrap;
  }
  function showId(id) {
    const url = new URL(location.href);
    if (id) url.searchParams.set("harness", id);
    else url.searchParams.delete("harness");
    history.replaceState(null, "", url);
  }
  function modal(title) {
    if (popup?.open) popup.close();
    const dlg = el("dialog", null, "hs-dialog");
    popup = dlg;
    dlg.setAttribute("aria-label", title);
    const close = button("×", () => dlg.close(), "icon");
    close.setAttribute("aria-label", "Close");
    dlg.append(group("row", el("h2", title), close));
    dlg.onclose = () => {
      if (popup === dlg) {
        activeId = null;
        showId(null);
        popup = null;
      }
      dlg.remove();
    };
    document.body.append(dlg);
    dlg.showModal();
    return dlg;
  }
  function use(row) {
    popup?.close();
    window.launchHarness(row);
  }
  function section(title, ...items) {
    const section = el("section", null, "hs-section");
    section.append(el("h3", title), ...items);
    return section;
  }
  function fold(title, ...items) {
    const d = el("details", null, "hs-fold");
    d.append(el("summary", title), ...items);
    return d;
  }
  function details(row, notice = "") {
    const siblings = releases(row);
    const pin = siblings.find((v) => v.installed);
    const dlg = modal(row.title);
    activeId = row.id;
    showId(row.id);
    const version = el("select");
    version.setAttribute("aria-label", "Harness version");
    for (const v of siblings)
      version.add(
        new Option(
          "v" +
            v.version +
            " · " +
            (v.installed ? "Installed" : state[v.status]),
          v.id,
          false,
          v.id === row.id,
        ),
      );
    version.onchange = () =>
      details(siblings.find((v) => v.id === Number(version.value)));
    const status = group(
      "row hs-release",
      version,
      el("small", "By " + row.publisher),
    );
    dlg.append(status, el("p", row.description));
    if (notice) dlg.append(el("p", notice, "hs-success"));
    const perms = group("hs-permissions");
    for (const permission of row.permissions)
      perms.append(group("", icon("check", 15), el("span", permission)));
    perms.append(
      el("small", "The recipe requests no file access or shell commands."),
    );
    if (pin && pin.id !== row.id) {
      const changed = row.permissions.filter(
        (p) => !pin.permissions.includes(p),
      );
      for (const permission of pin.permissions)
        if (!row.permissions.includes(permission))
          changed.push("Removed · " + permission);
      for (const [key, label, fallback] of [
        ["cpu_cores", "CPU cores", 1],
        ["memory_mib", "Memory (MiB)", 256],
        ["license", "License", "Project only"],
      ]) {
        if ((pin[key] ?? fallback) !== (row[key] ?? fallback))
          changed.push(
            label +
              " " +
              (pin[key] ?? fallback) +
              " → " +
              (row[key] ?? fallback),
          );
      }
      perms.append(
        el(
          "p",
          "Currently installed · v" +
            pin.version +
            ". " +
            (changed.length
              ? "Changes · " + changed.join(", ")
              : "No additional permissions."),
          "hs-warn",
        ),
      );
    }
    dlg.append(
      section(
        "Access and limits",
        perms,
        el(
          "div",
          (row.cpu_cores ?? 1) +
            ((row.cpu_cores ?? 1) === 1 ? " CPU core · " : " CPU cores · ") +
            (row.memory_mib ?? 256) +
            " MiB · " +
            (row.license ?? "Project only"),
          "hs-limits",
        ),
        el("small", "Entry point · " + entryPoint),
        el(
          "div",
          row.model +
            "  ·  " +
            row.max_steps +
            " steps  ·  " +
            row.budget +
            " calls  ·  " +
            row.timeout +
            "s per call",
          "hs-limits",
        ),
      ),
    );
    const fields = [el("p", row.objective, "copy")];
    if (row.context)
      fields.push(el("strong", "Sample context"), el("p", row.context, "copy"));
    if (row.literature_query)
      fields.push(
        el("strong", "Public Crossref query"),
        el("p", row.literature_query, "copy"),
      );
    dlg.append(fold("Objective and sample inputs", ...fields));
    const e = row.evaluation;
    const evaluation = section("Evaluation");
    if (e) {
      evaluation.append(
        group(
          "row",
          el(
            "strong",
            e.verdict === "validated"
              ? "Manifest validated"
              : e.verdict === "supported"
                ? "CPU sample reproduced"
                : "Inconclusive",
          ),
          el("time", date(e.at)),
        ),
        el("p", e.summary, "copy"),
      );
      if (e.evidence)
        evaluation.append(
          fold("Evaluation evidence", el("p", e.evidence, "copy")),
        );
    } else
      evaluation.append(
        el(
          "p",
          row.literature_query || row.model !== "cpu"
            ? "Validation checks the manifest without calling an external service."
            : "Run the sample to check this recipe before approval.",
        ),
      );
    dlg.append(evaluation);
    const activity = row.events
      .slice()
      .reverse()
      .map((evt) =>
        group(
          "row",
          el("span", evt.actor + " · " + evt.action),
          el("time", date(evt.at)),
        ),
      );
    dlg.append(
      fold(
        "Version history and integrity",
        el("small", "SHA-256"),
        el("code", row.digest),
        ...activity,
      ),
    );
    const error = el("p", null, "error");
    error.setAttribute("role", "alert");
    const controls = group("actions");
    function action(label, key, message, cls = "") {
      const b = button(
        label,
        async () => {
          error.textContent = "";
          if (
            key === "revoke" &&
            !window.confirm(
              "Revoke " +
                row.title +
                " v" +
                row.version +
                " for everyone in this project? This permanently removes all pins and stops queued or running studies using this version.",
            )
          )
            return;
          if (
            key === "install" &&
            pin &&
            !window.confirm(
              "Replace your installation of v" +
                pin.version +
                " with v" +
                row.version +
                "?",
            )
          )
            return;
          for (const x of controls.querySelectorAll("button"))
            x.disabled = true;
          version.disabled = true;
          try {
            const result = await api("harnesses/" + row.id + "/" + key, {});
            if (key === "approve" || key === "uninstall") filter = "all";
            if (key === "install") filter = "installed";
            if (key === "revoke") filter = "revoked";
            await refresh(true);
            if (dlg.open)
              details(rows.find((v) => v.id === row.id) || result, message);
            else toast(message);
          } catch (e) {
            error.textContent = e.message;
            for (const x of controls.querySelectorAll("button"))
              x.disabled = false;
            version.disabled = false;
          }
        },
        cls,
      );
      controls.append(b);
    }
    if (row.status !== "revoked" && canWrite()) {
      if (row.status === "approved") {
        if (row.installed) {
          if (lead())
            controls.append(
              button("Use harness", () => use(row), "primary", "run"),
            );
          action("Uninstall", "uninstall", "Removed from your installations.");
        } else {
          const label = pin
            ? compare(row, pin) > 0
              ? "Roll back to v"
              : "Update to v"
            : "Install v";
          action(
            label + row.version,
            "install",
            "Pinned v" + row.version + " for your account.",
            "primary",
          );
        }
      }
      if (
        row.status === "pending" &&
        lead() &&
        e &&
        ["validated", "supported"].includes(e.verdict)
      )
        action("Approve", "approve", "Approved for the project.", "primary");
      action(
        e ? "Re-evaluate" : "Evaluate",
        "evaluate",
        "Evaluation saved.",
        !e ? "primary" : "",
      );
      controls.append(button("Make a copy", () => publish(row, true)));
      if (!row.builtin) {
        if (lead() || actor.name === row.publisher)
          controls.append(button("New version", () => publish(row, false)));
      }
      if (lead()) action("Revoke", "revoke", "Version revoked.", "hs-revoke");
    }
    if (row.status === "revoked")
      dlg.append(
        el("p", "This version has been revoked and cannot be used.", "hs-warn"),
      );
    controls.append(
      button("Export JSON", () => exportRecipe(row), "", "download"),
    );
    dlg.append(error, controls);
  }
  const entryPoint = "research-os.objective.v1";
  const numbers = ["max_steps", "budget", "timeout", "cpu_cores", "memory_mib"];
  const manifestKeys = [
    "title",
    "slug",
    "version",
    "objective",
    "description",
    "context",
    "model",
    "literature_query",
    "license",
    "entry_point",
    ...numbers,
  ];

  function exportRecipe(row) {
    const recipe = Object.fromEntries(manifestKeys.map((k) => [k, row[k]]));
    Object.assign(recipe, {
      entry_point: entryPoint,
      license: row.license ?? "Project only",
      cpu_cores: row.cpu_cores ?? 1,
      memory_mib: row.memory_mib ?? 256,
    });
    const link = document.createElement("a");
    link.download = row.slug + "-" + row.version + ".json";
    link.href = URL.createObjectURL(
      new Blob([JSON.stringify(recipe, null, 2) + "\n"], {
        type: "application/json",
      }),
    );
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 15000);
  }

  async function importRecipe(file) {
    if (!file) return;
    if (file.size > 512 * 1024)
      return toast("Choose a JSON manifest smaller than 512 KiB.");
    try {
      const recipe = JSON.parse(await file.text());
      if (
        !recipe ||
        typeof recipe !== "object" ||
        Array.isArray(recipe) ||
        Object.entries(recipe).some(
          ([k, v]) =>
            !manifestKeys.includes(k) ||
            (numbers.includes(k)
              ? !Number.isSafeInteger(v)
              : typeof v !== "string"),
        ) ||
        (Object.hasOwn(recipe, "entry_point") &&
          recipe.entry_point !== entryPoint) ||
        !["title", "slug", "description", "objective"].every((k) =>
          recipe[k]?.trim(),
        )
      ) {
        return toast(
          "Invalid manifest. Only declarative Research OS recipe fields are allowed.",
        );
      }
      publish(null, false, recipe);
    } catch {
      toast("Could not read this file as a Research OS JSON manifest.");
    }
  }

  function publish(original = null, copy = false, draft = null) {
    const dlg = modal(
      original && !copy ? "Publish a new version" : "Publish harness",
    );
    showId(null);
    activeId = null;
    const form = el("form", null, "hs-publisher");
    const base = draft || original || {};
    if (draft)
      form.append(
        el(
          "p",
          "Imported as an editable draft. Check the model, search terms, sample data and license before sharing. Use a new slug or version if this one already exists.",
          "hs-warn",
        ),
      );
    form.append(
      el(
        "p",
        "Share a reusable objective with this project. Each release is immutable and needs evaluation and lead approval.",
      ),
    );
    function field(name, label, max, placeholder, def = "", opts = {}) {
      const group = el("label", label);
      const input = el(opts.rows ? "textarea" : "input");
      input.name = name;
      input.placeholder = placeholder;
      input.required = !opts.optional;
      if (opts.rows) input.rows = opts.rows;
      if (opts.min != null) {
        input.type = "number";
        input.min = opts.min;
        input.max = max;
      } else input.maxLength = max;
      input.value = base[name] ?? def;
      group.append(input);
      return group;
    }
    const title = field("title", "Name", 100, "E.g. Latency comparison");
    const slug = field("slug", "Unique slug", 64, "latency-comparison");
    const version = field("version", "Version", 20, "1.0.0", "1.0.0");
    const key = slug.querySelector("input"),
      ver = version.querySelector("input");
    key.pattern = "[a-z][a-z0-9]*(?:-[a-z0-9]+)*";
    key.title =
      "Lowercase letters and digits separated by single hyphens. Start with a letter.";
    ver.pattern =
      "(0|[1-9][0-9]{0,5})[.](0|[1-9][0-9]{0,5})[.](0|[1-9][0-9]{0,5})";
    ver.title = "Use three numbers such as 1.0.0.";
    if (copy) {
      key.value = "";
      ver.value = "1.0.0";
      title.querySelector("input").value = (base.title + " copy").slice(0, 100);
    }
    if (original && !copy) {
      key.readOnly = true;
      const parts = releases(base)[0].version.split(".").map(Number);
      parts[2]++;
      ver.value = parts.join(".");
    } else {
      let manual = !!draft;
      const suggest = () => {
        if (!manual)
          key.value = title
            .querySelector("input")
            .value.toLowerCase()
            .replace(/[^a-z0-9]+/g, "-")
            .slice(0, 64)
            .replace(/^-|-$/g, "");
      };
      title.querySelector("input").oninput = suggest;
      key.oninput = () => {
        manual = true;
      };
      suggest();
    }
    form.append(
      title,
      group("hs-pair", slug, version),
      field(
        "description",
        "Description",
        600,
        "When should collaborators use this harness?",
        "",
        { rows: 2 },
      ),
      field(
        "objective",
        "Research objective",
        4000,
        "Describe the analysis and what needs to be checked.",
        "",
        { rows: 3 },
      ),
      field(
        "context",
        "Sample context · visible to this project",
        32000,
        "Baseline: 4, 5, 6\nCandidate: 1, 2, 20",
        "",
        { rows: 3, optional: true },
      ),
      group(
        "hs-pair",
        field("model", "Model ID", 128, "cpu", "cpu"),
        field("license", "License", 100, "Project only", "Project only"),
      ),
      group(
        "hs-resource-fields",
        field("cpu_cores", "CPU cores", 256, "1", 1, { min: 1 }),
        field("memory_mib", "Memory (MiB)", 1048576, "256", 256, { min: 64 }),
      ),
      el("small", "Fixed entry point · " + entryPoint),
      field(
        "literature_query",
        "Crossref search · optional",
        300,
        "Use public search terms only.",
        "",
        { optional: true },
      ),
      group(
        "number-fields",
        field("max_steps", "Steps", 6, "4", 4, { min: 1 }),
        field("budget", "Call budget", 15, "8", 8, { min: 3 }),
        field("timeout", "Seconds per call", 300, "90", 90, { min: 10 }),
      ),
      el(
        "p",
        "CPU samples use one or two lines of numbers. Adding a Crossref query switches to bibliography screening. External models may send the objective and data to a provider.",
        "muted",
      ),
    );
    const error = el("p", null, "error");
    error.setAttribute("role", "alert");
    form.append(
      error,
      group(
        "actions",
        submit("Submit for review", "primary"),
        button("Cancel", () => dlg.close()),
      ),
    );
    form.onsubmit = async (ev) => {
      ev.preventDefault();
      const values = Object.fromEntries(new FormData(form));
      for (const k of Object.keys(values)) values[k] = values[k].trim();
      for (const k of numbers) values[k] = Number(values[k]);
      values.entry_point = entryPoint;
      if (values.budget < values.max_steps + 2)
        return (error.textContent =
          "Allow two calls beyond the maximum step count.");
      if (values.literature_query && values.timeout < 30)
        return (error.textContent =
          "Allow at least 30 seconds for literature screening.");
      ev.submitter.disabled = true;
      try {
        const row = await api("harnesses", values);
        filter = "pending";
        term = "";
        await refresh(true);
        if (dlg.open) details(row, "Submitted for evaluation and approval.");
      } catch (e) {
        error.textContent = e.message;
        ev.submitter.disabled = false;
      }
    };
    dlg.append(form);
  }
  function card(row) {
    const set = releases(row);
    const link = group(
      "hs-caption",
      el("h3", row.title),
      el("span", "v" + row.version, "hs-number"),
    );
    const body = group(
      "hs-body",
      link,
      el("p", row.description),
      group(
        "hs-labels",
        metric("cpu", row.model === "cpu" ? "CPU" : row.model),
        el(
          "span",
          row.literature_query
            ? "Crossref"
            : row.max_steps + (row.max_steps === 1 ? " step" : " steps"),
        ),
        el("span", row.budget + " calls"),
      ),
    );
    const image = art(row);
    image.append(badge(row));
    const actions = group(
      "row hs-actions",
      el("small", row.builtin ? "Research OS" : row.publisher),
    );
    actions.append(
      row.installed && lead()
        ? button("Use harness", () => use(row), "primary", "run")
        : button(
            row.status === "pending"
              ? "Review version"
              : row.status === "approved" && !row.installed && canWrite()
                ? "Review & install"
                : "View details",
            () => details(row),
          ),
    );
    const root = el("article", null, "surface hs-card");
    const open = button("", () => details(row), "hs-open");
    open.setAttribute("aria-label", "View " + row.title + " details");
    if (set.length > 1)
      body.append(
        el(
          "small",
          set.length +
            " versions" +
            (set.some((v) => v.installed && v.id !== row.id)
              ? " · v" + set.find((v) => v.installed).version + " pinned"
              : ""),
        ),
      );
    root.append(image, body, open, actions);
    return root;
  }
  function render(container, data) {
    if (!Array.isArray(data)) return;
    rows = data;
    const focus = panel?.querySelector("input") === document.activeElement;
    const search = el("input");
    search.type = "search";
    search.value = term;
    search.placeholder = "Search harnesses";
    search.setAttribute("aria-label", "Search harnesses");
    const tabs = group("hs-tabs"),
      catalog = group("hs-grid");
    const top = group(
      "row hs-top",
      el("p", "Reusable research methods shared with this project."),
    );
    if (canWrite()) {
      const load = el("input");
      load.type = "file";
      load.accept = ".json,application/json";
      load.hidden = true;
      load.setAttribute("aria-label", "Harness manifest");
      load.onchange = () => {
        const file = load.files[0];
        load.value = "";
        importRecipe(file);
      };
      top.append(
        group(
          "actions",
          load,
          button("Import JSON", () => load.click()),
          button("Publish harness", () => publish(), "primary", "plus"),
        ),
      );
    }
    const tools = group(
      "row hs-tools",
      tabs,
      group("search", icon("search"), search),
    );
    panel = group("hs-root", top, tools, catalog);
    container.replaceChildren(panel);
    const draw = () => {
      const filtered = rows.filter((row) =>
        [row.title, row.description, row.publisher, row.slug, row.model]
          .join(" ")
          .toLowerCase()
          .includes(term.trim().toLowerCase()),
      );
      const listBy = (id) => {
        const matches = filtered.filter((row) =>
          id === "all"
            ? row.status !== "revoked"
            : id === "installed"
              ? row.installed
              : row.status === id,
        );
        const map = new Map();
        for (const row of matches.sort(compare))
          if (!map.has(row.slug)) map.set(row.slug, row);
        return [...map.values()];
      };
      tabs.replaceChildren();
      catalog.replaceChildren();
      for (const [id, label] of choices) {
        const items = listBy(id);
        if (id === "revoked" && !items.length && filter !== id) continue;
        const b = button(label, () => {
          filter = id;
          draw();
        });
        b.setAttribute("aria-pressed", filter === id);
        b.append(el("span", items.length));
        tabs.append(b);
        if (filter === id) for (const item of items) catalog.append(card(item));
      }
      if (!catalog.childElementCount)
        catalog.append(
          group(
            "surface hs-empty",
            el(
              "h3",
              term
                ? "No matching harnesses"
                : filter === "installed"
                  ? "No harnesses installed"
                  : "Nothing here yet",
            ),
            el(
              "p",
              term
                ? "Try a different name, model or publisher."
                : "Review a harness from the project catalog to get started.",
            ),
            button("Browse all", () => {
              term = "";
              filter = "all";
              search.value = "";
              draw();
            }),
          ),
        );
    };
    search.oninput = () => {
      term = search.value;
      draw();
    };
    draw();
    if (focus) search.focus();
    const id = Number(new URL(location.href).searchParams.get("harness"));
    const deep = rows.find((r) => r.id === id);
    if (deep && !popup?.open && activeId !== id) details(deep);
    if (id && !deep && !popup?.open) {
      showId(null);
      toast("This harness version is unavailable in this project.");
    }
  }
  return { render };
})();
