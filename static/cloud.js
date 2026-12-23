"use strict";

// This component consumes the dashboard projection only. It never requests a
// session or places a search term, report, or selection in browser storage.
window.cloudDashboard = (() => {
  const mounted = new WeakMap();
  const paths = {
    Portfolio: "M3 4h7v6H3z M14 4h7v6h-7z M3 14h7v6H3z M14 14h7v6h-7z",
    "In review": "M12 3a9 9 0 1 0 .001 0 M12 7v5l3 2",
    Findings: "M5 3h14v18l-7-4-7 4z M9 10l2 2 4-5",
    Reports: "M5 2h9l5 5v15H5z M14 2v6h5 M9 12h6 M9 16h4",
    search: "M17 17l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0",
    arrow: "M9 6l6 6-6 6",
    back: "M20 12H4m7 7-7-7 7-7",
    external: "M6 18 18 6 M7 6h11v11",
    download: "M12 2v13m-5-5 5 5 5-5 M4 16v5h16v-5",
  };
  function glyph(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox","0 0 24 24");
    svg.setAttribute("aria-hidden","true");
    const path = document.createElementNS(svg.namespaceURI,"path");
    path.setAttribute("d",paths[name]);
    svg.append(path);
    return svg;
  }
  function node(tag, cls, ...children) {
    const item = document.createElement(tag);
    if (cls) item.className = "rc-" + cls;
    item.append(...children.filter(v => v != null));
    return item;
  }
  function button(cls, fn, ...children) {
    const b = node("button", cls, ...children);
    b.type = "button";
    b.onclick = fn;
    return b;
  }
  const reportLabel = item => item.sources?.length ? "Synthesis report" : "Saved result";
  const date = value => value && Number.isFinite(Date.parse(value))
    ? new Date(value).toLocaleDateString(undefined, {month:"short", day:"numeric", year:"numeric"}) : "";
  const newest = (a,b) => (Date.parse(b.when) || 0) - (Date.parse(a.when) || 0);
  const count = (n, noun) => n + " " + noun + (n === 1 ? "" : "s");
  const meta = (...values) => node("span", "meta", values.filter(Boolean).join(" · "));
  const title = row => row.item?.title || row.study.title;
  const text = row => row.item?.summary || row.item?.text || "";
  function excerpt(row) {
    // Multiple saves from one study can have the same title and date.
    const lines = text(row).slice(0,1200).split(/\r?\n/);
    const lead = lines.find(line => line.trim() && !/^\s*(?:#|[|>])/.test(line)) || lines[0];
    return node("span","excerpt",lead.replace(/[*_`]/g, "").trim().slice(0,210));
  }
  function progress(study) {
    if (!study.total) return null;
    const bar = node("progress", "progress");
    bar.max = study.total;
    bar.value = study.accepted;
    bar.setAttribute("aria-label","Accepted tasks");
    return node("span", "meter", bar, meta(study.accepted + " of " + study.total + " accepted"));
  }
  function results(study) {
    return [
      ...study.reports.map(item => ({study, item, when:item.created_at, type:"Reports"})),
      ...study.findings.map(item => ({study, item, when:item.accepted_at, type:"Findings"})),
    ].sort(newest);
  }
  function save(row) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text(row)],{type:"text/markdown;charset=utf-8"}));
    a.download = (row.type === "Findings" ? "finding-" : "report-") + row.item.id + ".md";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  function sourceList(row) {
    const sources = row.item.sources || [];
    if (!sources.length) return null;
    const box = node("div", "sources", node("h3", "", "Accepted sources"));
    for (const source of sources) {
      const id = source.contribution_id;
      const finding = row.study.findings.find(f => f.id === id && f.task_id === source.task_id);
      const label = "Task #" + source.task_id + " · Contribution #" + id;
      if (!finding) {
        box.append(meta(label));
        continue;
      }
      const ref = node("details","source", node("summary","",finding.title,meta(label, finding.author)));
      // Long research documents are formatted only when opened.
      ref.ontoggle = () => {
        if (ref.open && ref.childElementCount === 1) ref.append(renderResearchText(finding.summary));
      };
      box.append(ref);
    }
    return box;
  }
  function mount(host, data, options = {}) {
    const prior = mounted.get(host);
    const studyRows = data.studies.map(study => ({study, when:study.updated_at})).sort(newest);
    const all = studyRows.flatMap(row => results(row.study)).sort(newest);
    const sections = {
      Portfolio: studyRows,
      "In review": studyRows.filter(row => row.study.review > 0),
      Findings: all.filter(row => row.type === "Findings"),
      Reports: all.filter(row => row.type === "Reports"),
    };
    const state = prior?.root.parentNode === host && prior.project === data.project &&
      prior.name === data.name ? prior : {section:"Portfolio",query:"",detail:false};
    const focused = state.input === document.activeElement;
    const selection = focused && state.input.selectionStart;
    const root = node("div", "overview");
    const top = node("div", "head", node("div","",node("h1","","Research overview"),
      node("p","","Track progress and read results here. Manage research in the Mac app.")));
    if (options.onMac) {
      top.append(button("mac",options.onMac,"Mac setup",glyph("external")));
    } else if (options.macUrl) {
      const link = node("a","mac","Mac setup",glyph("external"));
      link.href = options.macUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      top.append(link);
    }
    const nav = node("div","stats");
    nav.setAttribute("role","group");
    nav.setAttribute("aria-label","Filter research");
    const input = node("input");
    input.type = "search";
    input.autocomplete = "off";
    input.value = state.query;
    input.placeholder = "Search studies and results";
    input.setAttribute("aria-label",input.placeholder);
    const heading = node("h2");
    const found = node("span","sr");
    found.setAttribute("role","status");
    const tools = node("div","tools",heading,found,node("label","search",glyph("search"),input));
    const list = node("div","list");
    const reader = node("section","reader");
    reader.tabIndex = -1;
    reader.setAttribute("aria-label","Research details");
    const layout = node("div","layout",list,reader);
    const empty = node("div","empty");
    root.append(top, nav, tools, layout, empty);
    const key = row => JSON.stringify([row.study.id,row.type,row.item?.id]);
    function display(row, fromList) {
      const study = row.study;
      const report = row.type === "Reports";
      const label = report ? reportLabel(row.item) : row.item ? "Accepted finding" : "Study";
      const back = button("back",() => {
        if (!fromList) {
          const parent = studyRows.find(r => r.study.id === study.id);
          display(parent,true);
          reader.focus();
        } else {
          root.classList.remove("rc-detail");
          state.detail = false;
          list.querySelector('[aria-current="true"]')?.focus();
        }
      },glyph("back"),fromList ? "Back to list" : "Back to study");
      if (fromList) back.classList.add("rc-mobile");
      state.reading = key(row);
      const strap = node("div","strap",node("span","kind",label));
      if (row.item) strap.append(button("save",() => save(row),glyph("download"),"Download Markdown"));
      reader.replaceChildren(back,strap,node("h2","",title(row)));
      if (row.item) {
        const details = report ? (row.item.sources?.length && count(row.item.sources.length,"source")) :
          "Task #" + row.item.task_id + (typeof row.item.id === "number" ? " · Contribution #" + row.item.id : "");
        reader.append(meta(study.title !== title(row) && study.title,row.item.author,date(row.when),details),
          renderResearchText(text(row)));
        const refs = report && sourceList(row);
        if (refs) reader.append(refs);
      } else {
        const studyResults = results(study);
        reader.append(meta(date(row.when) && "Updated " + date(row.when),
          study.review && study.review + " in review", study.active && study.active + " active"));
        const bar = progress(study);
        if (bar) reader.append(bar);
        if (!studyResults.length) {
          reader.append(node("p","note",study.review ? "Review is pending in the Mac app. Accepted findings will appear here." :
            "No results yet. Accepted findings and completed reports will appear here."));
        }
        for (const type of ["Reports","Findings"]) {
          const group = studyResults.filter(entry => entry.type === type);
          if (!group.length) continue;
          reader.append(node("h3","group",type === "Reports" ? "Reports and saved results" : "Accepted findings"));
          for (const entry of group) {
            const note = type === "Reports" ? (entry.item.sources?.length && count(entry.item.sources.length,"source")) : entry.item.author;
            reader.append(button("result",() => {
              display(entry,false);
              reader.focus();
            },node("span","",node("strong","",title(entry)),excerpt(entry),
              meta(note,date(entry.when))),glyph("arrow")));
          }
        }
      }
    }
    function draw(restore = false) {
      heading.textContent = {
        Portfolio:"Study portfolio", "In review":"Studies in review",
        Findings:"Accepted findings", Reports:"Reports and saved results",
      }[state.section];
      for (const tab of nav.children) tab.setAttribute("aria-pressed",tab.dataset.section === state.section);
      const query = state.query.trim().toLocaleLowerCase();
      const matches = row => [row.study.title,title(row),text(row),row.item?.author]
        .some(value => value && value.toLocaleLowerCase().includes(query));
      const rows = sections[state.section].filter(row => !query || matches(row) ||
        (!row.item && results(row.study).some(matches)));
      found.textContent = count(rows.length,"match");
      const selection = rows.find(row => key(row) === state.selected) || rows[0];
      layout.hidden = !rows.length;
      empty.hidden = !!rows.length;
      list.replaceChildren();
      reader.replaceChildren();
      root.classList.toggle("rc-detail",!!rows.length && !!state.detail);
      if (!rows.length) {
        const [label,description] = query ? ["No matching results","Try another title, author or phrase."] :
          !studyRows.length ? ["Your research will appear here","Use Research OS for Mac to save a result or delegate work. Return here to follow progress and read findings."] :
          {
            "In review":["No studies in review","Studies with submissions awaiting review will appear here."],
            Findings:["No accepted findings yet","Findings appear here after the study owner accepts them in the Mac app."],
            Reports:["No reports yet","Save an answer in the Mac app to read it here. Completed synthesis reports appear with their accepted sources."],
          }[state.section];
        empty.replaceChildren(glyph(query ? "search" : state.section),node("h2","",label),node("p","",description));
        if (query) empty.append(button("clear",() => {input.value = ""; input.oninput(); input.focus();},"Clear search"));
        return;
      }
      state.selected = key(selection);
      for (const row of rows) {
        const {study,item} = row;
        const b = button("study",() => {
          state.selected = key(row);
          state.detail = true;
          root.classList.add("rc-detail");
          list.querySelector('[aria-current="true"]')?.removeAttribute("aria-current");
          b.setAttribute("aria-current","true");
          display(row,true);
          if (matchMedia("(max-width: 760px)").matches) reader.focus();
        });
        if (row === selection) b.setAttribute("aria-current","true");
        const status = study.review > 0 ? study.review + " in review" :
          study.total && study.accepted === study.total ? "All accepted" :
          study.active ? "In progress" : study.total ? "Planned" : "Saved result";
        const info = item ? meta(study.title,item.author) : progress(study);
        const caption = item ? (row.type === "Reports" ? reportLabel(item) : "Finding") : status;
        const badge = node("span","badge",caption);
        if (!item && study.review) badge.classList.add("rc-waiting");
        b.append(node("span","line",badge,meta(date(row.when))),node("strong","",title(row)));
        if (item) b.append(excerpt(row));
        if (info) b.append(info);
        list.append(b);
      }
      const child = restore && !selection.item && results(selection.study).find(r => key(r) === state.reading);
      display(child || selection,!child);
    }
    for (const [name,rows] of Object.entries(sections)) {
      const tab = button("tab",() => {
        state.section = name;
        state.selected = null;
        state.detail = false;
        draw();
      },glyph(name),node("span","",name),node("strong","",rows.length));
      tab.dataset.section = name;
      tab.setAttribute("aria-label", name + ", " + rows.length + (name === "In review" ? (rows.length === 1 ? " study" : " studies") : ""));
      nav.append(tab);
    }
    input.oninput = () => {
      state.query = input.value;
      state.detail = false;
      draw();
    };
    mounted.set(host,Object.assign(state,{root,input,project:data.project,name:data.name}));
    draw(true);
    host.replaceChildren(root);
    if (focused) {
      input.focus({preventScroll:true});
      input.setSelectionRange(selection,selection);
    }
  }
  return {mount};
})();
