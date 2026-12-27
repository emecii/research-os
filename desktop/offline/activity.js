"use strict";

// Native runners emit stage codes only. Never display arbitrary provider text,
// raw arguments, hidden reasoning or output fragments in the activity stream.
window.StudioActivity=(()=>{
  const stages=Object.freeze({
    supervising:"Independent completion review started",supervised:"Completion review returned",
    reviewStopped:"Completion review unavailable",approved:"Runner authorized",started:"Local process started",sandbox:"Read-only sandbox confirmed",
    opened:"New conversation opened",resumed:"Conversation reopened",accepted:"Request accepted",
    activity:"Provider activity",receiving:"Response streaming",commentary:"Progress message received",
    final:"Final message received",usage:"Usage report received",denied:"Permission request declined",
    command:"Command started",commandDone:"Command finished",commandFailed:"Command did not succeed",
    plan:"Plan updated",sent:"Task sent to local runner",retry:"Retry sent to local runner",
    answer:"Answer returned",interrupted:"Turn interrupted",cancelled:"Stop requested",
    method:"Method review requested",evidence:"Evidence review requested",challenge:"Counterexample review requested",
    reviewed:"Review returned",reviewFailed:"Review interrupted",preparing:"Preparing local conversation"
  });
  const describe=code=>typeof code==="string" && Object.hasOwn(stages,code)?stages[code]:null;
  const limit=120;
  function mount(batch,label,element,live=false) {
    const node=element("details","","runner-console");
    node.open=live;
    const head=element("summary"), badge=element("span",live?"Live activity":"Activity log");
    const since=element("span","","runner-since"), log=element("div","","runner-events");
    head.append(badge,since);
    log.setAttribute("role","log");
    log.setAttribute("aria-label","Local runner events");
    log.setAttribute("tabindex","0");
    const note=element("div","Local events only. Prompts, commands and private output are hidden.","runner-caption");
    node.append(head,log,note);
    const tasks=new Map(batch.tasks.map((t,i)=>[t.id,{provider:label[t.provider]||"Agent",number:i+1}]));
    let last=0;
    function render(event) {
      const task=tasks.get(event?.taskId), message=describe(event?.code);
      if (!task || !message || !Number.isSafeInteger(event.at) || event.at<1 || event.at>8640000000000000) return;
      const follow=log.scrollHeight-log.scrollTop-log.clientHeight<24;
      const row=element("div");
      const date=new Date(event.at), time=element("time",date.toTimeString().slice(0,8));
      time.dateTime=date.toISOString();
      const reviewing=["supervising","supervised","reviewStopped"].includes(event.code);
      const provider=reviewing && label[batch.pilot?.campaign?.reviewer] || task.provider;
      const name=(batch.tasks.length>1?"#"+task.number+" ":"")+provider;
      row.append(time,element("span",name),element("span",message));
      log.append(row);
      while (log.childElementCount>limit) log.firstChild.remove();
      if (follow) log.scrollTop=log.scrollHeight;
    }
    for (const event of (batch.activity||[]).slice(-limit)) render(event);
    function tick(_task,now=Date.now()) {
      if(!last || !live) return;
      const elapsed=Math.floor(Math.max(0,now-last)/1000);
      const next=elapsed>=30?"No new event for "+elapsed+"s":elapsed>1?elapsed+"s since last event":"Just updated";
      if (next!==since.textContent) since.textContent=next;
      node.classList.toggle("runner-quiet",elapsed>=30);
    }
    function push(task,code) {
      if (!live || !task || !describe(code)) return;
      if (!tasks.has(task.id)) {
        const index=batch.tasks.indexOf(task);
        if (index<0) return;
        tasks.set(task.id,{provider:label[task.provider]||"Agent",number:index+1});
      }
      last=Date.now();
      tick(task,last);
      const events=batch.activity ||= [];
      const previous=events.at(-1);
      if (previous?.code===code && previous.taskId===task.id) return;
      const event={at:last,taskId:task.id,code};
      events.push(event);
      if (events.length>limit) events.splice(0,events.length-limit);
      render(event);
    }
    return {node,push,tick};
  }
  return Object.freeze({mount,describe});
})();
