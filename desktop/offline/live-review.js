"use strict";
// The direct task is the transport. Never serialize the notebook, sender's
// conversation, local filesystem paths, provider identity or prior attempts.
function studioReviewContext(record) {
  const {name:originalName,entrypoint,timeout,files,record:{result:expected}}=window.ResearchEvidence.handoff(record);
  const name=record.objective?"Autonomous experiment":originalName;
  const context=JSON.stringify({format:"research-os/live-review-v1",name,entrypoint,timeout,files,expected});
  if (context.length>64000) throw Error("This review exceeds 64,000 characters. Use Save handoff for the full package.");
  return context;
}
window.studioReviewContext=studioReviewContext;

function studioLiveReview(ui,{rpc,action,board,inbox,select,inspect,submit}) {
  const {$,sheet,button,element,controls,explain,details,changed,draw,current,library,
    exclusive,uuid,experiments,label,busy,field}=ui;
  const format="research-os/live-review-v1";
  const criteria=["Reproduce the supplied script in a fresh sandbox.",
    "Report discrepancies, limitations and artifact hashes."];
  function unpack(t) {
    if (!t.assignee || t.target!=="member" || typeof t.context!=="string" || t.context.length>64000) return null;
    try {
      const pack=JSON.parse(t.context);
      if (pack?.format!==format || typeof pack.name!=="string" || !pack.expected?.image_id ||
          !Array.isArray(pack.files) || !Array.isArray(pack.expected.files)) return null;
      return pack;
    } catch {return null;}
  }
  async function dispatch(s,record,brief) {
    if (!brief || brief.length>1600) throw Error("Describe the review in up to 1,600 characters.");
    if (current()!==s || busy()) throw Error("Finish your current work before sharing.");
    const context=studioReviewContext(record);
    const {name,files,expected}=JSON.parse(context);
    const data=await exclusive(board);
    if (!data || current()!==s) return;
    sheet("Private lab review");
    const members=data.members.filter(m=>m.id!==data.me.id);
    const back=button("Back",()=>experiments.report(s,record));
    if (!members.length) {
      explain("No other lab members are available. Invite a collaborator or save a file instead.");
      controls(back);
      return;
    }
    const assignee=select($("fields"),"Reviewer",[["","Choose a lab member"],...members.map(m=>[m.id,m.name+" · #"+m.id])],"");
    const provider=select($("fields"),"Preferred agent",[["any","Reviewer chooses"],...["claude","codex","copilot"].map(a=>[a,label[a]])],"any");
    const minutes=field("Active minutes","30");
    minutes.type="number";minutes.min=1;minutes.max=1440;
    explain("Shared title · Review · "+name);
    explain(brief);
    explain("Only the selected reviewer and the lab server receive this task. Check for sensitive material in the code, inputs, logs and outputs. The reviewer must claim the task and approve execution.");
    const material=element("details");
    material.append(element("summary","Review shared data · "+files.length+" source files · "+context.length.toLocaleString()+" characters"));
    for (const file of files) material.append(details(file.name,file.content));
    material.append(details("Receipt, logs and outputs",JSON.stringify(expected,null,2)));
    $("fields").append(material);
    const id=uuid();
    controls(back,button("Send private task",async()=>{
      const recipient=Number(assignee.value),budget=Number(minutes.value);
      if (!members.some(m=>m.id===recipient)) throw Error("Choose a reviewer first.");
      if (!Number.isInteger(budget)||budget<1||budget>1440) throw Error("Choose 1–1,440 active minutes.");
      const task={id,title:("Review · "+name).slice(0,300),description:brief,context,criteria,assignee:recipient,
        target:"member",provider:provider.value,budget,dependsOn:[]};
      const out=await exclusive(async()=>{
        s.taskLinks ||= {};
        s.taskLinks[id]={provider:s.provider||s.destination||"codex",title:task.title,status:"posting",experimentId:record.id};
        if (!await changed(s)) throw Error("Save your notebook before sending.");
        const response=await rpc("post",null,{tasks:[task]});
        s.taskLinks[id].status=response.tasks[0].status;
        const saved=await changed(s);
        draw(false);
        if (!saved) throw Error("Task sent. Retry saving before closing.");
        return response;
      });
      if (out) await inbox(s);
    },"primary"));
  }

  function offer(data,t,s) {
    const pack=unpack(t);
    if (!pack || t.owner!==data.me.id || t.status!=="running") return;
    explain("This task contains untrusted code. Review the script and files before approval. Runs save to your current local notebook. Only the reviewed return is sent.");
    controls(button("Verify locally",async()=>{
      if (busy()) throw Error("Finish the active run first.");
      const notebook=current();
      const latest=await exclusive(()=>rpc("show",t.id));
      if (!latest || latest.owner!==data.me.id || latest.revision!==t.revision || latest.status!=="running")
        throw Error("The task changed. Refresh the inbox.");
      const limit=2*pack.timeout+10;
      if (limit>latest.remainingSeconds) throw Error("Too little active time remains for both runs.");
      const entrypoint=pack.files.find(f=>f.name===pack.entrypoint);
      if (!entrypoint) throw Error("Review package has no entrypoint.");
      sheet("Inspect shared experiment");
      explain("From another lab member · "+pack.name);
      const source=details(entrypoint.name,entrypoint.content);
      source.open=true;
      $("fields").append(source);
      for (const f of pack.files) if (f!==entrypoint) $("fields").append(details(f.name,f.content));
      controls(button("Back",()=>inspect(data,t,s)),button("Review verification plan",()=>{
        experiments.preview(notebook,pack.name,pack,pack.expected,()=>inspect(data,t,s),async record=>{
          const hashes=record.result.files.map(f=>f.name+" · SHA-256 "+f.sha256);
          const draft={findings:record.summary||"Verification interrupted. See the incomplete run.",
            evidence:["Reviewer runtime · "+record.result.image_id,
              ...(record.verdict?.checks||[]).map(c=>(c.ok?"Pass":"Fail")+" · "+c.label+" · "+c.detail),
              ...hashes,"Review scope is limited to the shared code and inputs. No independent validation of raw data."].join("\n"),
            experimentId:record.id};
          const root=library();
          root.taskDrafts ||= {};
          root.taskDrafts[t.id]=draft;
          if (!await changed()) throw Error("Review held locally. Retry saving before returning it.");
          submit(t,s);
        });
      },"primary"));
    }));
  }
  return {dispatch,offer,unpack};
}
