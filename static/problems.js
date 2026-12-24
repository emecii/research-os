"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const dialog = document.querySelector("dialog");
  const methods = {human:"Without AI", assisted:"AI-assisted", agent:"AI-generated"};
  const statuses = {review:"In review", changes:"Changes requested", challenged:"Under challenge", ready:"Ready for acceptance", accepted:"Accepted"};
  let token = "", me, problems = [], generation = 0;
  const current = () => location.hash ? problems.find(p => p.id === location.hash.slice(1)) : problems[0];
  const lines = value => value.split(/\r?\n/).map(v => v.trim()).filter(Boolean);
  const time = value => new Date(value).toLocaleString(undefined, {dateStyle:"medium",timeStyle:"short"});
  const count = (n, word) => n + " " + word + (n === 1 ? "" : "s");
  const uuid = () => "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, k => {
    const n = crypto.getRandomValues(new Uint8Array(1))[0];
    return (k === "x" ? n & 15 : (n & 3) | 8).toString(16);
  });
  function el(tag, cls, ...children) {
    const element = document.createElement(tag);
    if (cls) element.className = cls;
    element.append(...children);
    return element;
  }
  const small = text => el("small","",text);
  const stack = (...children) => el("div","stack",...children);
  const row = (...children) => el("div","row",...children);
  const heading = text => el("h3","",text);
  const fold = (label, ...nodes) => el("details","",el("summary","",label),...nodes);
  function button(label, fn, cls = "") {
    const b = el("button",cls,label);
    b.type = "button";
    b.onclick = fn;
    return b;
  }
  function notice(message, error = false) {
    $("status").className = error ? "error" : "";
    $("status").textContent = message;
  }
  async function request(path, body) {
    const res = await fetch("/api/problems" + path, {
      cache:"no-store", redirect:"error", method:body ? "POST" : "GET",
      headers:{Authorization:"Bearer " + token, ...(body && {"Content-Type":"application/json"})},
      body:body && JSON.stringify(body)
    });
    if (res.status >= 500) throw Error("The lab server is unavailable. Try again shortly.");
    const data = await res.json();
    if (!res.ok) throw Object.assign(Error(data.error || "Could not complete that action."),{status:res.status});
    return data;
  }
  function logout() {
    const old = token;
    const version = ++generation;
    window.labEmail.revoke(old).catch(() => {
      if (generation === version) notice("Signed out of this tab. Server sign-out could not be confirmed.",true);
    });
    token = ""; me = null; problems = [];
    $("identity").textContent = $("token").value = $("search").value = "";
    $("logout").hidden = $("workspace").hidden = true;
    $("welcome").hidden = false;
    dialog.close();
    for (const id of ["editor","detail","list"]) $(id).replaceChildren();
    notice("");
  }
  async function load() {
    const version = ++generation;
    notice("Opening problems…");
    try {
      const data = await request("");
      if (version !== generation) return;
      me = data.me;
      problems = data.problems;
      $("identity").textContent = me.name;
      $("welcome").hidden = true;
      $("logout").hidden = $("workspace").hidden = false;
      $("new-problem").hidden = me.role !== "lead";
      notice("");
      render();
    } catch (e) {
      if (version !== generation) return;
      if (!me || e.status === 401 || e.status === 403) logout();
      notice(e.message,true);
    }
  }
  const emailLogin = window.labEmail.setup(async credential => {
    token = credential;
    $("token").value = "";
    await load();
  });
  $("signin").onsubmit = async e => {
    e.preventDefault();
    emailLogin.then(clear => clear?.());
    token = $("token").value.trim();
    $("token").value = "";
    $("email-submit").disabled = $("login").disabled = true;
    await load();
    $("email-submit").disabled = $("login").disabled = false;
  };
  $("logout").onclick = logout;
  $("refresh").onclick = load;
  $("search").oninput = list;
  window.addEventListener("hashchange", () => { if (me) { dialog.close(); render(); } });
  window.addEventListener("pagehide", logout);
  $("close").onclick = () => dialog.close();
  dialog.onclose = () => $("editor").replaceChildren();

  function field(name, label, maxLength, rows = 0, value = "", placeholder = "") {
    const input = el(rows ? "textarea" : "input");
    Object.assign(input,{name,required:true,maxLength,value,placeholder});
    if (rows) input.rows = rows;
    return el("label","",label,input);
  }
  function checkbox(name, label, checked = false) {
    const input = el("input");
    Object.assign(input,{name,type:"checkbox",checked});
    return el("label","row",input,el("span","",label));
  }
  function select(name, label, options, value) {
    const input = el("select");
    input.name = name;
    for (const [k,v] of Object.entries(options)) input.add(new Option(v,k));
    if (value) input.value = value;
    return el("label","",label,input);
  }
  function conditional(control, target, test) {
    const update = () => {
      target.hidden = !test(control.value);
      target.lastChild.required = !target.hidden;
    };
    control.onchange = update;
    update();
  }
  function editor(action, title, hint, fields, submit, path, payload) {
    const form = el("form");
    form.id = action + "-form";
    const error = el("p","error");
    error.setAttribute("role","alert");
    const save = el("button","primary",submit);
    save.type = "submit";
    form.append(...fields, small("Visible to your lab. Keep private notes and access codes out."),error,save);
    $("editor").replaceChildren(form);
    $("heading").textContent = title;
    $("hint").textContent = hint;
    dialog.showModal();
    form.onsubmit = async e => {
      e.preventDefault();
      const version = generation;
      const data = new FormData(form);
      const text = name => String(data.get(name) || "").trim();
      save.disabled = $("close").disabled = true;
      dialog.oncancel = event => event.preventDefault();
      error.textContent = "";
      try {
        const problem = await request(path,payload(text, data));
        if (!me || version !== generation) return;
        const index = problems.findIndex(p => p.id === problem.id);
        if (index < 0) problems.unshift(problem);
        else problems[index] = problem;
        dialog.close();
        $("search").value = "";
        history.replaceState(null,"","#" + problem.id);
        render();
        notice("Saved to your lab.");
      } catch (e) {
        error.textContent = e.message;
      } finally {
        save.disabled = $("close").disabled = false;
        dialog.oncancel = null;
      }
    };
  }
  $("new-problem").onclick = () => {
    const id = uuid();
    editor("problem","Post a problem","Set the checks every solution must pass. You’ll make the final decision.",[
      field("title","Problem title",300),
      field("description","Research question",16000,4,"","What should a solution explain or demonstrate?"),
      field("criteria","Success criteria · one per line",43000,3,"","Show the derivation\nCheck a boundary case"),
      select("reviewers","Independent reviewers required",{1:"1 reviewer",2:"2 reviewers",3:"3 reviewers"}),
      checkbox("requireReproduction","Require a reviewer to reproduce the result")
    ],"Post problem","",t => ({id,title:t("title"),description:t("description"),criteria:lines(t("criteria")),
      reviewers:Number(t("reviewers")),requireReproduction:!!t("requireReproduction")}));
  };
  function submitSolution(p,s) {
    const method = select("method","How did you solve it?",methods,s?.method);
    const tool = field("aiTool","AI tool or model",180,0,s?.aiTool || "");
    conditional(method.lastChild,tool,v => v !== "human");
    const links = field("artifacts","Artifact links · optional, one HTTPS URL per line",43000,2,s?.artifacts.join("\n"));
    links.lastChild.required = false;
    const id = s?.id || uuid();
    editor("solution",s ? "Revise solution" : "Submit solution",s ?
      "Your previous version stays available. The new version needs fresh reviews." :
      "Submitting makes you a contributor. You won’t be able to review other solutions to this problem.",[
      method,tool,field("approach","Approach",16000,3,s?.approach),
      field("findings","Findings",64000,4,s?.findings),
      field("evidence","Evidence and verification steps",64000,4,s?.evidence),links
    ],s ? "Submit revision" : "Submit solution","/" + p.id + "/submit",t => ({
      id,...(s && {revision:s.revision}),method:t("method"),...(t("method") !== "human" && {aiTool:t("aiTool")}),
      approach:t("approach"),findings:t("findings"),evidence:t("evidence"),artifacts:lines(t("artifacts"))
    }));
  }
  function decision(p,s,action,c) {
    const path = "/" + p.id + "/" + s.id + "/" + action;
    const comment = field("comment","Reason and evidence",4096,4);
    const fields = [];
    const context = s.authorName + " · Version " + s.revision + ". ";
    const [label,hint] = {
      review:["Record review","Check each criterion the solution meets. Unchecked criteria request changes. Reviewing rules out submitting a solution."],
      challenge:["Submit challenge","Explain what needs checking. An open challenge suspends acceptance."],
      resolve:["Resolve challenge","Record how this challenge affects the result."],
      accept:["Confirm acceptance","Accept this version on behalf of the lab. Its author cannot revise an accepted version."]
    }[action];
    if (action === "review") {
      const reproduction = select("reproduction","Did you reproduce the result?",{none:"Did not attempt",passed:"Yes, results matched",failed:"No, results differed"});
      const evidence = field("reproductionEvidence","How you checked and what you observed",16000,4);
      conditional(reproduction.lastChild,evidence,v => v !== "none");
      const conflict = checkbox("conflictFree","I reviewed this independently and have no conflict of interest.");
      conflict.firstChild.required = true;
      fields.push(...p.criteria.map(v => checkbox("checks",v)), reproduction,evidence,conflict);
    }
    if (c) fields.push(el("p","note",c.comment),select("uphold","Decision",{"":"Select a decision",yes:"Uphold and request changes",no:"Dismiss challenge"}));
    if (c) fields.at(-1).lastChild.required = true;
    if (action === "accept") {
      comment.firstChild.textContent = "Decision note · optional";
      comment.lastChild.required = false;
    }
    editor(action,label,context + hint,[...fields,comment],label,path,(t,data) => ({
      revision:s.revision,comment:t("comment"),
      ...(action === "review" && {checks:Array.from($("review-form").querySelectorAll("[name=checks]"),i => i.checked),
        conflictFree:data.has("conflictFree"),reproduction:t("reproduction"),
        ...(t("reproduction") !== "none" && {reproductionEvidence:t("reproductionEvidence")})}),
      ...(c && {challengeId:c.id,uphold:t("uphold") === "yes"})
    }));
  }
  function list() {
    const search = $("search").value.trim().toLowerCase();
    const items = problems.filter(p => p.title.toLowerCase().includes(search)).map(p => {
      const n = p.solutions.filter(s => s.status === "accepted").length;
      const b = button(el("span","",p.title),() => { location.hash = p.id; },"item");
      b.append(small(count(p.solutions.length,"solution") + (n ? " · " + n + " accepted" : " · " + p.creatorName)));
      if (current() === p) b.setAttribute("aria-current","true");
      return b;
    });
    $("list").replaceChildren(...items);
    if (!items.length && search) $("list").append(small("No matching problems."));
    $("search").hidden = !problems.length;
  }
  function record(label,r) {
    return stack(el("strong","",label + " · " + r.name),small(time(r.at)),renderResearchText(r.comment));
  }
  function solution(p,s,prior = false) {
    const owner = p.creator === me.id;
    const mine = s.author === me.id;
    const card = el("article",prior ? "note" : "card");
    card.dataset.solution = s.id;
    card.append(el("div","row spread",heading(s.authorName + " · v" + s.revision),
      el("span","tag " + s.status,statuses[s.status])),
      small([methods[s.method],s.aiTool,time(s.submittedAt)].filter(Boolean).join(" · ")),
      renderResearchText(s.findings));
    const details = stack(el("strong","","Approach"),renderResearchText(s.approach),
      el("strong","","Evidence"),renderResearchText(s.evidence));
    for (const link of s.artifacts) {
      if (!/^https:\/\//i.test(link)) continue;
      const a = el("a","",link);
      Object.assign(a,{href:link,target:"_blank",rel:"noopener noreferrer"});
      details.append(a);
    }
    details.append(small("Submission SHA-256 · " + s.sha256));
    card.append(fold("Approach and evidence",details));
    const reproduced = s.reviews.some(r => r.reproduction === "passed");
    const reviewLabel = count(s.reviews.length,"review") + (reproduced ? " · Reproduction reported" :
      p.requireReproduction ? " · Reproduction needed" : "");
    if (s.reviews.length) {
      const reviews = stack();
      for (const r of s.reviews) {
        const review = record("Independent review",r);
        review.classList.add("note");
        review.append(el("ol","",...r.checks.map((ok,i) => el("li","",(ok ? "Pass · " : "Fail · ") + p.criteria[i]))),
          el("strong","",{none:"Reproduction not attempted",passed:"Results matched",failed:"Results differed"}[r.reproduction]));
        if (r.reproductionEvidence) review.append(renderResearchText(r.reproductionEvidence));
        reviews.append(review);
      }
      const log = fold(reviewLabel,reviews);
      log.open = owner || mine;
      card.append(log);
    } else card.append(small(reviewLabel));
    if (s.acceptance) card.append(record(s.status === "accepted" ? "Accepted" : "Acceptance suspended",s.acceptance));
    for (const c of s.challenges) {
      const panel = record("Challenge",c);
      panel.classList.add("note");
      if (c.resolution) {
        const r = c.resolution;
        panel.append(record(r.uphold ? "Upheld" : "Dismissed",r));
        if (r.revokedAcceptance) panel.append(record("Acceptance revoked",r.revokedAcceptance));
      } else if (owner && !prior) {
        panel.append(button("Resolve",() => decision(p,s,"resolve",c)));
      }
      card.append(panel);
    }
    if (prior) return card;
    if (s.history.length) card.append(fold("Earlier versions",stack(...s.history.map(v => solution(p,v,true)))));
    const actions = row();
    if (mine && !s.acceptance) actions.append(button("Revise",() => submitSolution(p,s)));
    if (owner && s.status === "ready") actions.append(button("Accept solution",() => decision(p,s,"accept"),"primary"));
    if (!mine && !owner) {
      if (!s.acceptance && !p.solutions.some(v => v.author === me.id) && !s.reviews.some(r => r.reviewer === me.id))
        actions.append(button("Review solution",() => decision(p,s,"review"),"primary"));
      if (!s.challenges.some(c => c.author === me.id && !c.resolution))
        actions.append(button("Challenge",() => decision(p,s,"challenge")));
    }
    if (actions.childElementCount) card.append(actions);
    return card;
  }
  function render() {
    list();
    const p = current();
    const detail = $("detail");
    if (!p && location.hash) {
      detail.replaceChildren(el("article","card",heading("Problem unavailable"),
        el("p","","Check that you have the right lab access code and link, or select another problem.")));
      return;
    }
    if (!p) {
      detail.replaceChildren(el("article","card",heading("No problems yet"),el("p","",me.role === "lead" ?
        "Post a question and define what would count as a good answer. Lab members can submit their own work or use AI." :
        "When a lab lead posts a problem, you can submit a solution or independently check someone else’s work.")));
      return;
    }
    if (location.hash !== "#" + p.id) history.replaceState(null,"","#" + p.id);
    const brief = el("article","card",
      el("p","kicker","Research problem"),el("h2","",p.title),small(p.creatorName + " · " + time(p.createdAt)),
      renderResearchText(p.description),
      el("div","stack note",el("strong","","Success criteria"),el("ol","",...p.criteria.map(c => el("li","",c))),
        small(count(p.reviewers,"independent reviewer") + (p.requireReproduction ? " · Reproduction required" : " · Reproduction optional") + " · Final decision by " + p.creatorName)));
    const bar = el("div","row spread",heading(count(p.solutions.length,"solution")));
    const reviewed = p.solutions.some(s => [s,...s.history].some(v => v.reviews.some(r => r.reviewer === me.id)));
    if (me.id !== p.creator && !reviewed && !p.solutions.some(s => s.author === me.id)) {
      const submit = button("Submit solution",() => submitSolution(p),"primary");
      submit.id = "submit-solution";
      bar.append(submit);
    }
    detail.replaceChildren(brief,bar,...p.solutions.map(s => solution(p,s)));
    if (!p.solutions.length) detail.append(small(p.creator === me.id ?
      "Share this page’s link with your lab. Contributors and reviewers each need their own lab access code." :
      "You can solve this by hand or use any AI tool. Include enough evidence for someone else to check your result."));
    if (reviewed) detail.append(small("You’re reviewing this problem, so you can’t submit a competing solution."));
  }
  logout();
})();
