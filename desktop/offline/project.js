"use strict";

// Derive a notebook-scoped view. Never copy the lab feed into agent prompts.
window.ProjectBoard=(()=>{
  const rank=["Decision","Interrupted","Review","Running","Ready","Waiting","Paused","Unclaimed","Posting","Answered","Accepted","Cancelled"];
  function rows(s,label) {
    const out=[];
    for (const [index,b] of (s.localRuns||[]).entries()) {
      const tasks=new Map(b.tasks.map(t=>[t.id,t]));
      const usable=new Set();
      for(let before=-1;before!==usable.size;) {
        before=usable.size;
        for(const t of b.tasks) if(t.answer && (!t.review || t.review.acknowledged || t.review.action==="continue") &&
          (t.dependsOn||[]).every(id=>usable.has(id))) usable.add(t.id);
      }
      for(const t of b.tasks) {
        const waiting=(t.dependsOn||[]).filter(id=>!usable.has(id)).map(id=>tasks.get(id)?.title||"Missing prerequisite");
        const review=t.review && !t.review.acknowledged && t.review.action!=="continue";
        const state=review?(t.review.held?"Paused":t.review.action==="supervisor"?(t.completion?"Withheld":"Review"):t.review.action==="pending"?"Review":"Decision"):t.answer?"Answered":
          t.interruption?"Interrupted":waiting.length?"Waiting":
          b.pilot?.state==="running" && b.pilot.activeTaskId===t.id?"Running":"Ready";
        const audit=window.ScientificReview?.summary(t);
        out.push({title:t.title,owner:label[t.provider]||"Local agent",state,waiting,
          source:"Local · Plan "+(s.localRuns.length-index),note:t.interruption?.reason||t.review?.reason||"",
          audit,answer:t.answer,criteria:t.criteria});
      }
    }
    const links=s.taskLinks||{};
    for(const t of Object.values(links)) {
      const waiting=(t.dependsOn||[]).filter(id=>links[id]?.status!=="accepted").map(id=>links[id]?.title||"External prerequisite");
      const state=({posting:"Posting",blocked:"Waiting",open:t.assignee?"Ready":"Unclaimed",running:"Running",review:"Review",paused:"Paused",accepted:"Accepted",cancelled:"Cancelled"})[t.status]||"Unknown";
      out.push({title:t.title,owner:t.ownerLabel||(t.owner?"Lab member":"Unassigned"),state,waiting,
        source:"Lab",note:t.progress,updated:t.updatedAt});
    }
    return out.sort((a,b)=>rank.indexOf(a.state)-rank.indexOf(b.state));
  }
  function show(s,ui,local,inbox) {
    const {sheet,element,button,controls,$,label,explain}=ui;
    sheet("Project overview");
    ResearchDirection.card(s,ui);
    const all=rows(s,label);
    const active=all.filter(t=>!["Answered","Accepted","Cancelled"].includes(t.state));
    const done=all.filter(t=>!active.includes(t));
    const board=element("section","","project-board");
    $("fields").append(board);
    if(!all.length) return explain("Delegate a task to track its owner, progress and prerequisites here.");
    const totals=element("div","","project-totals");
    for(const [name,states] of [["In progress",["Running"]],["Available",["Ready","Unclaimed"]],["Needs review",["Decision","Review"]],["On hold",["Interrupted","Waiting","Paused"]]]) {
      const cell=element("div");
      cell.append(element("strong",active.filter(t=>states.includes(t.state)).length),element("small",name));
      totals.append(cell);
    }
    board.append(totals);
    if(s.localRuns?.length) board.append(button("Research timeline",()=>ResearchTimeline.show(s,ui,local),"timeline-link"));
    function card(t) {
      const row=element("details"),head=element("summary"),body=element("div");
      const tag=element("span",t.state,"project-tag");
      tag.dataset.state=t.state;
      head.append(tag,element("strong",t.title));
      head.append(element("small",[t.owner,t.source,t.updated&&new Date(t.updated).toLocaleString()].filter(Boolean).join(" · ")));
      if(t.waiting.length) head.append(element("small","Waiting for "+t.waiting.join(", "),"project-wait"));
      if(t.note) head.append(element("small",t.note.slice(0,240)));
      if(t.audit) body.append(element("strong",t.audit.label),element("p",t.audit.detail));
      if(t.criteria?.length) body.append(element("small","Success criteria"),element("p",t.criteria.join("\n")));
      if(t.answer) body.append(element("p",t.answer));
      body.append(t.source==="Lab"?button("Open delegated tasks",inbox):button("Open local tasks",local));
      row.append(head,body);return row;
    }
    if(!active.length) board.append(element("p","No outstanding tasks. Answers and accepted work are below."));
    for(const t of active) board.append(card(t));
    if(done.length) {
      const archive=element("details","","project-history");
      archive.append(element("summary","Past work · "+done.length),...done.map(card));
      archive.open=!active.length;board.append(archive);
    }
    if(s.taskLinks && Object.keys(s.taskLinks).length) {
      explain("Lab activity is a saved snapshot. Open delegated tasks to refresh.");
      controls(button("Open delegated tasks",inbox));
    }
    if(s.localRuns?.length) controls(button("Open local tasks",local));
  }
  return Object.freeze({rows,show});
})();

// Reviews belong to one local notebook. Guest comments never become instructions.
window.ResearchDirection=(()=>{
  function panel(ui,heading,warning=false) {
    const box=ui.element("section","","north-panel"+(warning?" gate":""));
    box.append(ui.element("div",heading,"eyebrow"));
    ui.$("fields").append(box);
    return box;
  }
  function calibration(s,ui,box){
    if(!s.steering || !ui.calibrate)return;
    const {best,latest,open,gate}=researchSteering.summary(s);
    if(gate)return;
    const {element,button}=ui;
    const panel=element("div","","calibration");
    const minutes=element("input");
    minutes.type="number"; minutes.min="1"; minutes.max="60"; minutes.value="10";
    minutes.setAttribute("aria-label","Calibration minutes");
    const selected=[...new Set([best,latest])].filter(r=>r && r.comparable && !r.drift);
    const evidence=element("textarea");
    evidence.maxLength=32000;evidence.rows=5;
    evidence.setAttribute("aria-label","Calibration evidence");
    evidence.placeholder="Paste the observations to check. Your conversation stays private.";
    const weight={critical:4,major:2,minor:1};
    const notes=[...open].sort((a,b)=>weight[b.severity]-weight[a.severity]).slice(0,5);
    evidence.value=[...selected.map(r=>(r===best?"Best":"Latest")+" · "+r.scores.join("/")+" · "+r.evidence),
      ...notes.map(n=>n.severity+" · "+n.text)].join("\n");
    const preview=element("details");
    preview.open=!selected.length;
    preview.append(element("summary","Edit evidence · "+selected.length+" reviews, "+notes.length+" open notes"),evidence);
    const recent=[...(s.messages||[])].reverse().find(m=>["assistant","note"].includes(m.role)&&m.text?.trim());
    if(recent && recent.text.length<=32000)preview.append(button("Include latest "+(recent.role==="note"?"note":"answer"),()=>{
      const next=[evidence.value,recent.text].filter(Boolean).join("\n\n");
      if(next.length>32000)throw Error("Shorten the evidence before adding this text.");
      if(!evidence.value.endsWith(recent.text))evidence.value=next;
      validate();evidence.focus();
    },"north-link"));
    const run=button("Run calibration",()=>ui.calibrate(s,evidence.value,Number(minutes.value)),"primary");
    const validate=()=>{run.disabled=!minutes.value||!minutes.checkValidity()||!evidence.value.trim();};
    evidence.oninput=minutes.oninput=validate;validate();
    panel.append(element("small","Codex analyzes · Claude Code reviews · Local brief drafted automatically"),
      preview,ui.line(run,minutes,element("small","min")),
      element("small","One approval shares the objective, plan and evidence above with both providers. Read-only. No publishing."));
    box.append(panel);
  }
  function card(s,ui) {
    const {button,element,line}=ui;
    const current=s.steering;
    const status=current && researchSteering.summary(s);
    const box=panel(ui,current?"North Star · "+current.branch:"Research direction",!!status?.gate);
    const title=status?.gate?"Decision needed":current?"Review progress":"Set North Star";
    box.append(element("strong",current?.objective || "Keep every review anchored to the original question.","north-objective"));
    const summary=!current?"Pin a plan, compare evidence and keep side projects separate.":
      status.gate || [status.best?"Best "+status.best.score+"/100":"No benchmark yet",status.open.length+" open notes"].join(" · ");
    const row=line(element("small",summary),button(title,()=>show(s,ui)));
    row.classList.add("north-row");
    box.append(row);
    calibration(s,ui,box);
  }
  function check(parent,ui,text,checked=false) {
    const label=ui.element("label","","check");
    const input=ui.element("input");
    input.type="checkbox"; input.checked=checked;
    label.append(input,ui.element("span",text));parent.append(label);
    return input;
  }
  function ready(s,ui) {
    if (s!==ui.current() || ui.busy()) throw Error("Finish the current run before changing research direction.");
  }
  async function commit(s,ui,action) {
    ready(s,ui);
    action();
    ui.draw(false);
    const saved=await ui.exclusive(()=>ui.changed(s));
    show(s,ui);
    if (!saved) ui.notify(Error("Review changes are only in memory. Close this panel and retry saving."));
  }
  function setup(s,ui,fork=false) {
    const {button,sheet,field,explain,required,controls,close}=ui;
    const first=s.localRuns?.at(-1);
    const original=first?.pilot?.campaign?.objective ||
      s.messages.find(m=>m.role==="user" || m.role==="note")?.text ||
      s.draft || (s.title!=="Untitled research"?s.title:"");
    const tasks=(first?.tasks||[]).filter(t=>!t.cycle).map(t=>t.title).join("\n");
    sheet(fork?"New research branch":"Set North Star");
    if (fork) {
      const {best}=researchSteering.summary(s);
      explain("Start a separate local notebook. Scores, running tasks and permissions stay here.");
      if (best) ui.$("fields").append(ui.details("Best checkpoint to copy",best.answer||best.evidence));
    } else {
      explain("Confirm the original question and plan. Future changes of direction go in separate branches.");
    }
    const branch=fork?field("Branch name","",false,60):null;
    if (branch) branch.placeholder="Example · Learning theory";
    const objective=field("Original objective",s.steering?.objective||original.slice(0,1200),true,1200);
    objective.rows=3;
    objective.placeholder="What should the research answer?";
    const plan=field("Research plan",s.steering?.plan||tasks.slice(0,1200),true,1200);
    plan.rows=4;
    plan.placeholder="Which tests, constraints and outcomes define success?";
    if (!fork && (original.length>1200 || tasks.length>1200)) explain("A long suggestion was shortened. Check both fields before saving.");
    controls(button("Cancel",fork?()=>show(s,ui):close),button(fork?"Create branch":"Save North Star",()=>{
      ready(s,ui);
      const title=required(objective),outline=required(plan);
      if (fork) {
        const name=required(branch);
        if (name.toLowerCase()==="main" || ui.library().sessions.some(x=>x.steering?.parent?.session===s.id && x.steering.branch.toLowerCase()===name.toLowerCase()))
          throw Error("Choose a different branch name so you can tell these notebooks apart.");
        ui.addSession(researchSteering.fork(s,name,title,outline,ui.uuid()));
      } else return commit(s,ui,()=>researchSteering.start(s,title,outline));
    },"primary"));
  }
  function assessment(s,ui) {
    const {sheet,element,button,field,$,controls,required,explain}=ui;
    const {open,best}=researchSteering.summary(s);
    sheet("Record a review");
    const context=panel(ui,"North Star · "+s.steering.branch);
    context.append(element("strong",s.steering.objective),ui.details("Original plan",s.steering.plan));
    explain("Rate each dimension from 0 (missing) to 4 (strong). Use the same standard across rounds.");
    const rubric=element("div","","north-rubric");
    $("fields").append(rubric);
    const ratings=researchSteering.axes.map((name,i)=>{
      const row=element("label",name);
      const select=element("select");
      select.setAttribute("aria-label",name);
      select.append(new Option("Choose",""));
      for(let n=0;n<=4;n++) select.append(new Option(String(n),String(n)));
      row.append(select,element("small",best?"Best "+best.scores[i]+"/4":""));
      rubric.append(row);return select;
    });
    if (best) {
      const copy=button("Start with best scores",()=>{
        ratings.forEach((input,i)=>{if(!input.value)input.value=String(best.scores[i]);});
        copy.disabled=true;
        copy.textContent="Empty scores filled · Adjust as needed";
      },"north-link");
      $("fields").append(copy);
    }
    const notes=field("New review notes · one per line","",true,5000);
    notes.rows=3;
    notes.placeholder="Critical: Missing held-out test\nMajor: No baseline\nMinor: Clarify units";
    notes.parentElement.append(element("small","Up to 12 notes, 400 characters each. Unmarked notes are major."));
    let resolved=[];
    if (open.length) {
      const selection=panel(ui,"Which findings resolve an open note?");
      resolved=open.map(n=>[n.id,check(selection,ui,n.severity+" · "+n.text)]);
    }
    const evidence=field("Evidence for this assessment","",true,600);
    evidence.placeholder="Name the experiment, result or artifact that supports this review.";
    evidence.rows=3;
    const criteria=element("div","","north-checks");
    $("fields").append(criteria);
    const comparable=check(criteria,ui,"Same question, review scope and scoring standard",!s.steering.rounds.length);
    const drift=check(criteria,ui,"The work has moved away from the original plan");
    criteria.append(element("small","A change in scope stays in history without replacing a best score."));
    controls(button("Cancel",()=>show(s,ui)),button("Save review",()=>{
      const scores=ratings.map(input=>{
        if (!input.value) {input.focus();throw Error("Choose a score for each dimension.");}
        return Number(input.value);
      });
      const list=notes.value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean).map(raw=>{
        const match=raw.match(/^(critical|major|minor)\s*[:：]\s*/i);
        return {text:raw.slice(match?.[0].length||0),severity:match?.[1].toLowerCase()||"major"};
      });
      if (list.length>12||list.some(n=>!n.text||n.text.length>400)) throw Error("Enter up to 12 nonempty notes, each up to 400 characters.");
      const data={scores,notes:list,evidence:required(evidence),drift:drift.checked,comparable:comparable.checked&&!drift.checked,
        resolved:resolved.filter(([,box])=>box.checked).map(([id])=>id)};
      return commit(s,ui,()=>researchSteering.record(s,data));
    },"primary"));
  }
  function show(s,ui) {
    if (!s.steering) return setup(s,ui);
    const {sheet,element,button,details,controls,$,field,required}=ui;
    const g=s.steering;
    const {best,latest,gate,streak,open,totalWeight,closedWeight}=researchSteering.summary(s);
    const all=Array.from(g.rounds);
    const stamp=at=>new Date(at).toLocaleString(undefined,{month:"short",day:"numeric",hour:"numeric",minute:"2-digit"});
    const number=r=>g.rounds.findIndex(x=>x.id===r.id)+1;
    sheet("Research direction");
    const box=panel(ui,"North Star · "+g.branch);
    box.append(element("strong",g.objective,"north-objective"),details("Original plan",g.plan));
    calibration(s,ui,box);
    const sessions=ui.library().sessions;
    const parent=sessions.find(x=>x.id===g.parent?.session);
    const family=sessions.filter(x=>x.steering?.parent?.session===s.id);
    if (parent || family.length) {
      const links=element("div","","actions");
      for (const x of [parent,...family].filter(Boolean)) links.append(button((x===parent?"Parent · ":"Branch · ")+x.title,()=>{
        ui.library().current=x.id;ui.close();ui.draw();return ui.changed();
      },"north-link"));
      box.append(links);
    }
    if (gate) {
      const alert=panel(ui,"Decision needed",true);
      alert.append(element("strong",gate));
      if (latest) alert.append(element("p",latest.evidence));
      const why=field("What should change while keeping the original objective?","",true,500);
      why.placeholder="Example · Replace the proxy with a held-out test of the original outcome.";
      why.rows=3;
      alert.append(why.parentElement,element("small","This records your decision. It does not start work or approve resources."),
        button("Keep original direction",()=>commit(s,ui,()=>researchSteering.resume(s,required(why))),"primary"),
        button("Create branch instead",()=>setup(s,ui,true)));
    }
    if (latest) {
      const block=panel(ui,"Latest review · "+latest.status);
      const metrics=element("div","","north-metrics");
      for (const [key,val] of [["Latest",latest.score+"/100"],["Best checkpoint",best?best.score+"/100":"None"],
        ["Notes open",String(open.length)]]) {
        const item=element("div");
        item.append(element("small",key),element("strong",val));
        metrics.append(item);
      }
      block.append(metrics);
      if (latest.status==="Mixed") block.append(element("small","Some scores fell. The best checkpoint stays in place."));
      if (!gate && streak) block.append(element("small",streak+" of 3 reviews without improvement before a decision is required."));
      const chart=element("div","","north-comparison");
      block.append(element("small",latest.source+" · "+stamp(latest.at)),element("p",latest.evidence));
      const reference=latest.id===best?.id ? all.slice(0,-1).reverse().find(r=>["Baseline","Improved"].includes(r.status)) : best;
      const compare=reference && latest.comparable && !latest.drift;
      researchSteering.axes.forEach((name,i)=>{
        const value=latest.scores[i];
        const meter=element("div","","north-scale");
        meter.setAttribute("aria-hidden","true");
        for(let j=0;j<4;j++) meter.append(element("span","",j<value?"filled":""));
        const delta=compare?value-reference.scores[i]:0;
        chart.append(element("span",name),meter,element("span",value+"/4"),
          element("span",delta?(delta>0?"+":"")+delta:"",delta<0?"lower":"higher"));
      });
      block.append(chart,element("small",compare?"Change from the previous best · Review "+number(reference)+" · Each score is out of 4.":"Scores shown without a comparison."));
      if (best) block.append(details("Best checkpoint · Review "+number(best),[best.evidence,best.answer].filter(Boolean).join("\n\n")));
      if (totalWeight) {
        const notes=panel(ui,"Review notes");
        notes.append(element("strong",closedWeight+" of "+totalWeight+" weighted points resolved"),
          element("small","Critical = 4 · Major = 2 · Minor = 1. Closing a note requires evidence."));
        const order={critical:0,major:1,minor:2};
        for (const n of [...open].sort((a,b)=>order[a.severity]-order[b.severity])) {
          const row=element("div","","north-note");
          row.append(element("strong",n.severity,n.severity),element("span",n.text));notes.append(row);
        }
      }
      const history=element("section","","north-history");
      history.append(element("h3","Review history"));
      const noteById=new Map(all.flatMap(r=>r.notes.map(n=>[n.id,n.text])));
      for (let i=all.length;i>0;i--) {
        const r=all[i-1];
        for (const d of g.decisions.filter(d=>d.after===i))
          history.append(details("Direction confirmed · "+stamp(d.at),d.reason));
        const detail=[stamp(r.at)+" · "+r.source,researchSteering.axes.map((n,j)=>n+" "+r.scores[j]).join(" · "),
          r.evidence,...r.notes.map(n=>n.severity+" · "+n.text),...r.resolved.map(id=>"Resolved · "+noteById.get(id)),r.answer].filter(Boolean);
        history.append(details("Review "+i+" · "+r.status+" · "+r.score+"/100"+(best?.id===r.id?" · Best":""),detail.join("\n\n")));
      }
      $("fields").append(history);
    } else {
      ui.explain("Your first comparable review sets the baseline. Work pauses for a change of direction or three reviews without improvement.");
    }
    $("fields").append(details("How checkpoints are chosen",
      "Five equally weighted dimensions contribute up to 20 points each. An improvement needs at least one higher score and none lower. A critical issue blocks promotion.\n\nAlignment below 2 or a review flag pauses work. A branch starts a fresh comparison and keeps the original notebook intact."));
    if (!gate) controls(button(best?"Branch from best":"New branch",()=>setup(s,ui,true)),
      button("Record review",()=>assessment(s,ui),"primary"));
  }
  return Object.freeze({card,show});
})();
