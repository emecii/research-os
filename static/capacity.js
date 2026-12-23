"use strict";

// Match drafts in the browser. Nothing from an unpublished task is sent to the directory.
window.capacity = (() => {
  const labels = {
    codex: "Codex", claude: "Claude Code", custom: "Custom agent", cpu: "CPU", gpu: "GPU",
  };
  let pending;
  function directory() {
    if (!pending) {
      pending = api("capacity").finally(() => { pending = null; });
    }
    return pending;
  }
  function labeled(name, input) {
    const label = el("label", name);
    label.append(input);
    return label;
  }
  function numberInput(name, value, min, max) {
    const input = el("input");
    Object.assign(input, { name, type: "number", value, min, max, required: true });
    return input;
  }
  async function edit() {
    const d = el("dialog", null, "rs-dialog cap-dialog");
    d.setAttribute("aria-label", "My availability");
    d.onclose = () => d.remove();
    const form = el("form");
    const error = el("div", "", "error");
    error.setAttribute("role", "alert");
    const body = group("rs-body", el("p", "Loading availability…"));
    const actions = group("rs-submit", button("Cancel", () => d.close()));
    form.append(el("h2", "My availability"), body, error, actions);
    d.append(form);
    document.body.append(d);
    d.showModal();
    try {
      const { mine } = await directory();
      if (!d.open) return;
      const enabled = el("input");
      Object.assign(enabled, { type: "checkbox", name: "enabled", checked: mine.enabled });
      const show = el("label", null, "cap-toggle");
      show.append(enabled, el("strong", "Suggest me for new research tasks"));
      const config = el("fieldset", null, "cap-config");
      const offered = group("cap-options");
      for (const [key, text] of Object.entries(labels)) {
        const input = el("input");
        Object.assign(input, {
          type: "checkbox", name: "harnesses", value: key, checked: mine.harnesses.includes(key),
        });
        const option = el("label", null, "cap-toggle");
        option.append(input, el("span", text));
        offered.append(option);
      }
      const skills = el("input");
      Object.assign(skills, { name: "skills", value: mine.skills.join(", "),
        placeholder: "Python, statistics, literature review", maxLength: 334 });
      const slots = numberInput("slots", mine.slots, 1, 12);
      const cpu = numberInput("cpu_cores", mine.cpu_cores, 1, 256);
      const memory = numberInput("memory_mib", mine.memory_mib, 64, 1048576);
      config.append(
        el("legend", "What you can contribute"), offered,
        labeled("Skills · up to 8, comma separated", skills),
        group("cap-numbers", labeled("Task slots", slots), labeled("CPU cores", cpu),
          labeled("RAM (MiB)", memory)),
        el("small", "Slots are a preference. Assigned tasks and open tasks you pick up count until acceptance. Only the total is shared."),
      );
      const status = el("p", mine.enabled
        ? "Listed until " + date(mine.expires_at) + " · " + mine.load + " outstanding"
        : "Your availability is private.", "muted");
      const toggle = () => { config.hidden = config.disabled = !enabled.checked; };
      enabled.onchange = toggle;
      toggle();
      body.replaceChildren(status, show, el("small",
        "Share your declared resources, skills and workload count with this project for 7 days. No accounts are connected and no jobs start. Turn sharing off and save to remove this listing."), config);
      const save = submit("Save availability", "primary");
      actions.append(save);
      form.onsubmit = async (e) => {
        e.preventDefault();
        if (save.disabled) return;
        const payload = enabled.checked ? {
          enabled: true, slots: slots.valueAsNumber, cpu_cores: cpu.valueAsNumber,
          memory_mib: memory.valueAsNumber, harnesses: new FormData(form).getAll("harnesses"),
          skills: skills.value.split(",").map(s => s.trim()).filter(Boolean),
        } : { enabled: false };
        save.disabled = true;
        try {
          await api("capacity", payload);
          d.close();
          toast(payload.enabled ? "Availability shared for 7 days" : "Availability removed");
        } catch (err) {
          error.textContent = err.message;
        } finally {
          save.disabled = false;
        }
      };
    } catch (err) {
      body.replaceChildren();
      error.textContent = err.message;
    }
  }

  function matches(text, term) {
    const escaped = term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return new RegExp("(^|[^\\p{L}\\p{N}])" + escaped + "($|[^\\p{L}\\p{N}])", "iu").test(text);
  }
  function rankList(people, needs = {}, drafts = []) {
    const text = [needs.title, needs.brief, needs.text, needs.criteria, needs.model].join(" ");
    return people.flatMap(person => {
      const reserved = drafts.filter(id => id === person.id).length;
      const free = person.available - reserved;
      if (free <= 0 || Date.parse(person.expires_at) <= Date.now() ||
          person.cpu_cores < (needs.cpu_cores || 0) ||
          person.memory_mib < (needs.memory_mib || 0) ||
          (needs.required_harness && !person.harnesses.includes(needs.required_harness))) return [];
      const skills = person.skills.filter(s => matches(text, s));
      const tools = person.harnesses.filter(h => matches(text, h) || h === needs.harness);
      const reason = [
        ...skills, ...tools.map(h => labels[h]),
        free + "/" + person.slots + " slots free",
        reserved ? reserved + " in this draft" : "",
        person.cpu_cores + " cores · " + person.memory_mib + " MiB",
      ].filter(Boolean).join(" · ");
      const score = skills.length * 10 + tools.length * 4 + free / person.slots;
      return [{ ...person, score, reason }];
    }).sort((a,b) => b.score - a.score || a.load - b.load || a.name.localeCompare(b.name) || a.id - b.id);
  }
  async function rank(needs) {
    return rankList((await directory()).contributors, needs);
  }
  function mount(container, requirements, onChoose) {
    const box = group("cap-matches");
    container.replaceChildren(box);
    let card, form;
    const hint = el("small");
    const choices = group("cap-choices");
    const filters = el("details", null, "cap-filters");
    const capability = el("select");
    capability.add(new Option("Any", ""));
    for (const [key, text] of Object.entries(labels)) capability.add(new Option(text, key));
    const minimum = (title, max) => {
      const field = numberInput("", "", 1, max);
      field.required = false;
      field.placeholder = "Any";
      field.setAttribute("aria-label", title);
      return field;
    };
    const cpu = minimum("Minimum CPU cores", 256);
    const memory = minimum("Minimum RAM in MiB", 1048576);
    filters.append(el("summary", "Filter suggestions"),
      group("cap-numbers", labeled("Capability", capability), labeled("Min. CPU cores", cpu),
        labeled("Min. RAM (MiB)", memory)),
      el("small", "Self-reported availability. Filters only change suggestions. Include any requirements in your brief."));
    box.append(hint, choices, filters);
    let peers = [];
    function render() {
      if (!box.isConnected) return;
      const req = typeof requirements === "function" ? requirements() : requirements;
      const drafts = Array.from(form?.querySelectorAll('[name="assignee_id"]') || [])
        .filter(control => !card?.contains(control) && control.value)
        .map(control => Number(control.value));
      const text = card ? ["title", "brief", "criteria"].map(
        name => card.querySelector('[name="' + name + '"]')?.value || "").join(" ") : req?.text;
      const ranked = rankList(peers, {
        ...req, text,
        required_harness: capability.value || req?.required_harness,
        cpu_cores: Math.max(req?.cpu_cores || 0, cpu.valueAsNumber || 0),
        memory_mib: Math.max(req?.memory_mib || 0, memory.valueAsNumber || 0),
      }, drafts);
      hint.textContent = ranked.length ? "Suggested from shared availability · choose to assign"
        : peers.length ? "No matching slots free. You can still choose a collaborator."
        : "No teammates have shared availability yet.";
      filters.hidden = !peers.length;
      choices.replaceChildren();
      for (const person of ranked.slice(0, 2)) {
        const choose = button("Choose " + person.name + " · #" + person.id, () => {
          onChoose(person.id);
          form?.dispatchEvent(new Event("capacitychange"));
        });
        choices.append(group("cap-choice", choose, el("small", person.reason)));
      }
    }
    directory().then(({contributors}) => {
      if (!box.isConnected) return;
      card = container.closest(".rs-task-card");
      form = container.closest("form");
      peers = contributors;
      render();
      if (!form) {
        filters.oninput = render;
        return;
      }
      const signal = new AbortController();
      const options = {signal: signal.signal};
      const update = e => {
        if (!box.isConnected) return signal.abort();
        if (e.type === "capacitychange" || e.target.name === "assignee_id" ||
            card?.contains(e.target)) render();
      };
      form.addEventListener("capacitychange", update, options);
      form.addEventListener("input", update, options);
    }).catch(() => { hint.textContent = "Availability unavailable. Choose a collaborator manually."; });
  }
  return { settingsButton: () => button("My availability", edit), mount, rank };
})();
