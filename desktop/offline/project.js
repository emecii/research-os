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
