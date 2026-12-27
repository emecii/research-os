"use strict";

// Read only. Timeline text is never an input to a runner or a lab publication.
window.ResearchTimeline=(()=>{
  const time=at=>at && Number.isFinite(new Date(at).getTime())?
    new Date(at).toLocaleString(undefined,{month:"short",day:"numeric",hour:"numeric",minute:"2-digit",second:"2-digit"}):"";
  const excerpt=(text,n=280)=>{
    const line=String(text||"").replace(/^(?:Campaign|Autopilot):.*$/gim,"").replace(/^#+\s*/gm,"").replace(/[*_`]/g,"").replace(/\s+/g," ").trim();
    return line.length>n?line.slice(0,n).trimEnd()+"…":line;
  };
  function reviewCard(t,element) {
    const d=t.completion;
    const card=element("section","","supervisor-review");
    const status=d.newQuestion?"Next research question selected":({continue:d.workerSignal==="COMPLETE"?"Completion challenged":"Follow-up justified",
      complete:"Completion accepted",human:"Your decision needed",stalled:"Stopped"})[d.verdict];
    card.append(element("small",d.local?"Studio · Local safeguard":"Independent supervisor · "+(d.reviewer==="claude"?"Claude Code":d.reviewer==="codex"?"Codex":"Same provider")),
      element("strong",status),element("p",d.reason));
    if(d.evidence) card.append(element("blockquote",d.evidence));
    if(d.nextCheck) card.append(element("small",d.newQuestion?"Next question":"Next check"),element("p",d.nextCheck));
    return card;
  }
  function show(s,ui,local) {
    const {sheet,element,button,controls,$,label}=ui;
    sheet("Research timeline");
    const box=element("div","","research-history");
    $("fields").append(box);
    const runs=s.localRuns||[];
    const caption=(name,text)=>{
      const row=element("div","","history-note");
      row.append(element("strong",name),element("span",text));return row;
    };
    function fold(title) {
      const node=element("details");
      node.append(element("summary",title));return node;
    }
    function render(batch,host){
      const {pilot,tasks}=batch,c=pilot?.campaign,events=pilot?.events||[];
      const ledger=window.DecisionBriefs?.ledger(batch)||[];
      const unresolved=t=>t.review && !["continue","supervisor"].includes(t.review.action) && !t.review.acknowledged;
      const held=tasks.filter(unresolved);
      const issue=held.find(t=>!t.review.held);
      const active=tasks.find(t=>t.id===pilot?.activeTaskId);
      const state=pilot?.state;
      const next=state==="running"?"Working on "+(active?.title||"the approved plan"):
        issue?"Review “"+issue.title+"” before dependent work can continue.":held.length?"You put this work on hold. Dependent tasks are paused.":
        c?.reason || (state==="paused"?events.at(-1)?.message||"Review the remaining tasks before resuming.":
        tasks.every(t=>t.answer)?"No more tasks in this plan. Check the findings before relying on them.":"Open local tasks to review remaining work.");
      const banner=element("section","","history-banner");
      banner.append(element("small",[tasks.filter(t=>t.answer).length+" of "+tasks.length+" answered",
        pilot?.minutes&&pilot.minutes+" min approved",time(events[0]?.at)].filter(Boolean).join(" · ")));
      if(c?.paperGoal) banner.append(element("small","Paper goal"),element("h3",c.paperGoal),element("small","Opening question"));
      if(c?.objective) banner.append(element("h3",c.objective));
      banner.append(element("p",next));
      if(c?.skipped?.length) banner.append(element("small",c.skipped.length+" unused follow-up slots"));
      host.append(banner);
      if(ledger.length) {
        const list=fold("Decisions · "+ledger.length);
        for(const d of ledger) {
          const item=element("article");
          item.append(element("small",[time(d.at),d.actor,d.title].filter(Boolean).join(" · ")),
            element("strong",({supervisor:"Sent for independent review",advance:"Next research question selected",continue:"Continued within scope",human:"Requested your judgment",stop:"Stopped",complete:"Completion accepted",stalled:"No further check",hold:"Kept on hold",reuse:"Allowed provisional reuse",reviewed:"Reviewed the draft"})[d.action]||d.action),element("p",d.reason));
          list.append(item);
        }
        host.append(list);
      }
      if(batch.activity?.length && window.StudioActivity)
        host.append(StudioActivity.mount(batch,label,element,false).node);
      const when=t=>t.answeredAt||t.startedAt||(t.answer?0:Infinity);
      const ordered=tasks.slice().sort((a,b)=>when(a)-when(b));
      const track=element("ol");
      for(const t of ordered){
        const row=element("li");
        const parents=(t.dependsOn||[]).map(id=>tasks.find(x=>x.id===id));
        const waiting=parents.filter(x=>!x?.answer||unresolved(x));
        const outcome=window.ScientificReview?.summary(t);
        const status=unresolved(t)?(t.review.held?"On hold":"Needs review"):t.answer?outcome?.label||"Reported":t.interruption?"Interrupted":
          state==="running"&&t===active?"Running":waiting.length?"Waiting":"Planned";
        row.dataset.hold=String(!!(unresolved(t)||t.interruption));
        row.append(element("small",[time(t.answeredAt||t.startedAt),label[t.provider]||t.provider,status].filter(Boolean).join(" · ")),
          element("h3",t.title));
        if(t.answer) row.append(element("p",excerpt(t.answer)));
        if(waiting.length) row.append(caption("Needs",waiting.map(x=>x?.title||"Missing prerequisite").join(", ")));
        if(t.interruption) row.append(caption("Paused",t.interruption.reason));
        if(outcome?.detail) row.append(caption("Review",outcome.detail));
        if(t.completion) row.append(reviewCard(t,element));
        const more=fold(t.answer?"Brief and full answer":"Why this step");
        more.append(caption("Brief",t.description));
        if(t.criteria?.length) more.append(caption("Success",t.criteria.join(" · ")));
        if(parents.length) more.append(caption("Inputs",parents.map(x=>x?.title||"Unavailable").join(", ")));
        if(t.answer) more.append(renderResearchText(t.answer));
        row.append(more);track.append(row);
      }
      host.append(track);
      if(events.length) {
        const log=fold("Run log · "+events.length);
        for(const e of events) log.append(caption(time(e.at),e.message));
        host.append(log);
      }
    }
    for(const [i,batch] of runs.entries()) {
      const group=fold("Plan "+(runs.length-i)+" · "+(batch.pilot?.campaign?.objective||batch.tasks[0]?.title||"Local tasks"));
      box.append(group);
      if(!i){group.open=true;render(batch,group);}
      else group.addEventListener("toggle",()=>{if(group.open&&group.childElementCount===1)render(batch,group);});
    }
    controls(button("Open local tasks",local));
  }
  return Object.freeze({show,reviewCard});
})();
