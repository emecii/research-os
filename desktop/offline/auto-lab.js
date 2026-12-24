"use strict";

// The user selects files explicitly. No notebook transcript, prior prompts,
// working directories, or provider session IDs are part of this request.
function studioAutoLab(ui,host) {
  const {$,button,element,line,sheet,field,controls,explain,details,call,changed,draw,current,uuid,notify,busy}=ui;
  const stages={
    generating1:"Designing the experiment",generating2:"Revising after attempt 1",generating3:"Revising after attempt 2",
    executing1:"Running attempt 1",executing2:"Running attempt 2",executing3:"Running attempt 3",
    evaluating:"Checking the result",replaying:"Replaying in a fresh sandbox"
  };
  function select(label,items) {
    const wrap=element("label",label),input=element("select");
    for(const [value,text] of items) input.append(new Option(text,value));
    wrap.append(input);
    return wrap;
  }
  function start(s,{record,files=[]}={}) {
    if(host.locked()||busy()||current()!==s) throw Error("Finish your current run first.");
    sheet("Autonomous experiment");
    const objective=field("What should the agent test?", "",true,4000);
    objective.rows=3;
    objective.placeholder="Describe the comparison, what to measure and how to interpret the result.";
    const options=line(select("Agent",[["codex","Codex"],["claude","Claude Code"]]),
      select("Local runtime",[["monty","Monty"],["docker","Docker · standard library"],["science","Scientific Python"],["metal","Apple GPU · Metal"]]),
      select("Attempts",[["2","Up to 2"],["1","1 only"],["3","Up to 3"]]),
      select("Total limit",[["180","3 minutes"],["60","1 minute"],["300","5 minutes"],["600","10 minutes"]]));
    options.classList.add("auto-options");
    const [agent,runtime,attempts,limit]=options.querySelectorAll("select");
    const hint=element("small");
    hint.setAttribute("role","status");
    $("fields").append(options,hint);
    let ready=true,checking=0;
    runtime.onchange=async()=>{
      const ticket=++checking;
      const type=runtime.value;
      ready=type!=="science"&&type!=="metal";
      intro.textContent=(type==="metal"?"The agent designs an operation using your numeric inputs. Studio runs it on the GPU. ":"The agent writes Python and inspects execution errors. ")+
        "Each attempt has a 20-second execution limit. A fresh agent session receives the objective, selected files and feedback. Nothing goes to your lab until you share it.";
      metric.placeholder=type==="metal"?"count or first":"Numeric JSON field";
      objective.placeholder=type==="metal"?"Describe a vector sum, difference, elementwise product or matrix product using numeric arrays or a JSON input.":"Describe the comparison, what to measure and how to interpret the result.";
      hint.hidden=ready;
      go.disabled=!ready||add.disabled;
      if (ready) return;
      hint.textContent="Checking local resources…";
      const profiles=await call("computeProfiles").catch(()=>null);
      if (!runtime.isConnected||ticket!==checking) return;
      const state=ResearchFlow.environment(type,profiles);
      hint.textContent=state.reason;
      ready=!state.blocked;
      go.disabled=!ready||add.disabled;
    };
    const candidates=(record?.result.files||files).map(({name,content})=>({name,content}));
    const selected=new Set(record?[]:candidates);
    const items=element("div","","auto-files"),picker=element("input");
    picker.type="file";picker.multiple=true;picker.hidden=true;
    const add=button("Add data…",()=>picker.click());
    const render=()=>{
      items.replaceChildren();
      for(const f of candidates) {
        const box=element("input");box.type="checkbox";box.checked=selected.has(f);
        box.onchange=()=>{if(box.checked)selected.add(f);else selected.delete(f);};
        const label=element("label","","auto-file");
        label.append(box,element("span",f.name));
        const preview=details("Preview · "+f.content.length+" characters",f.content);
        const row=line(label,preview);
        const rename=button("Rename",()=>{
          const edit=element("input");
          edit.value=f.name;edit.maxLength=180;
          edit.setAttribute("aria-label","Input filename");
          row.replaceChildren(edit,button("Cancel",render),button("Apply",()=>{
            const name=edit.value.trim();
            if (!name||/[\\/:\u0000-\u001f]/.test(name)||[".","..","experiment.py","operation.json","output"].includes(name.toLowerCase())||
                candidates.some(other=>other!==f && other.name.toLowerCase()===name.toLowerCase()))
              throw Error("Choose a unique, flat filename.");
            f.name=name;render();$("problem").textContent="";
          }));
          edit.select();
        },"quiet");
        row.append(rename);
        items.append(row);
      }
    };
    $("fields").append(line(element("strong",record?"Select prior results to share":"Inputs"),add,picker),items);
    render();
    const criteria=element("details");
    criteria.append(element("summary","Success check · valid result.json and matching replay"));
    const metric=element("input"),value=element("input");
    metric.placeholder="Numeric JSON field";value.placeholder="Expected value";value.type="number";value.step="any";
    metric.setAttribute("aria-label","Numeric JSON field");value.setAttribute("aria-label","Expected value");
    const comparison=select("Condition",[["eq","="],["gte","≥"],["lte","≤"]]);
    criteria.append(element("p","Optional data check. Use a known invariant such as row count. Do not condition retries on a desired scientific finding."),line(metric,comparison,value));
    $("fields").append(criteria);
    const intro=element("p");
    $("fields").append(intro);
    picker.onchange=async()=>{
      add.disabled=go.disabled=true;
      try {
        for(const file of picker.files) {
          if(file.size>256000 || candidates.length>=19) throw Error("Choose up to 19 files and 64,000 characters total.");
          if(candidates.some(f=>f.name===file.name)) throw Error("That filename is already attached.");
          const f={name:file.name,content:new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer())};
          candidates.push(f);selected.add(f);render();
        }
      }catch(e){notify(e);}
      finally{picker.value="";add.disabled=false;go.disabled=!ready;}
    };
    const go=button("Start experiment",async()=>{
      if(host.locked()||busy()||current()!==s) throw Error("Finish the current run first.");
      if(!ready||add.disabled) throw Error("Wait for local resources and file selection.");
      const request={id:uuid(),objective:objective.value.trim(),provider:agent.value,runtime:runtime.value,
        maxAttempts:Number(attempts.value),maxSeconds:Number(limit.value),timeout:20,
        requiredOutput:"result.json",files:[...selected]};
      if(!request.objective) throw Error("Enter a research question.");
      if(request.files.reduce((n,f)=>n+f.content.length,0)>64000) throw Error("Select up to 64,000 characters of data.");
      if(metric.value.trim()||value.value) {
        if(!metric.value.trim()||!value.value||!Number.isFinite(value.valueAsNumber)) throw Error("Enter both a numeric field and an expected value.");
        request.criteria={key:metric.value.trim(),operator:comparison.querySelector("select").value,value:value.valueAsNumber};
      }
      host.setRunning(true);
      const fields=$("fields"),buttons=$("controls"),before=[...buttons.childNodes];
      const status=element("strong","Waiting for approval…"),elapsed=element("small");
      status.setAttribute("role","status");
      const stop=button("Stop experiment",async()=>{stop.disabled=true;status.textContent="Stopping…";await call("cancel");},"danger");
      fields.inert=true;$("close").disabled=true;$("problem").textContent="";
      buttons.replaceChildren(status,elapsed,stop);
      let first;
      window.studioExperimentActivity=(id,stage)=>{
        if(id!==request.id||stop.disabled)return;
        first??=Date.now();
        if(stages[stage]) status.textContent=stages[stage];
        else if(stage==="started" && status.textContent.startsWith("Waiting")) status.textContent="Starting "+agent.selectedOptions[0].text+"…";
      };
      const timer=setInterval(()=>{if(first) elapsed.textContent=Math.floor((Date.now()-first)/1000)+" / "+request.maxSeconds+" s";},500);
      let saved,next;
      try {
        const res=await call("autonomous",request);
        if(!res?.result || !res.snapshot || !Array.isArray(res.trajectory)) throw Error("No complete experiment record returned.");
        const verification=res.replay?await ResearchEvidence.verify(res.result,res.replay,res.snapshot):null;
        const ok=Boolean(res.passed && res.match && verification?.ok);
        const steps=res.trajectory.map(t=>({title:"Attempt "+t.attempt,status:t.issue?(t.metric!=null?"Criterion unmet":"Needs revision"):"Recorded"}));
        steps.push({title:"Replay and integrity",status:verification?.ok?"Matched":"Review needed"});
        next={...res,id:request.id,name:request.objective.slice(0,100),at:new Date().toISOString(),steps,
          verdict:verification,passed:ok,limits:{attempts:request.maxAttempts,seconds:request.maxSeconds,criteria:request.criteria||null},
          summary:(ok?"**Execution checks passed.**":"**Review needed.**")+" "+res.summary};
        (s.experiments ||= []).unshift(next);
        saved=await changed(s);
      } finally {
        clearInterval(timer);delete window.studioExperimentActivity;host.setRunning(false);
        fields.inert=false;$("close").disabled=false;buttons.replaceChildren(...before);
      }
      draw(false);host.report(s,next);
      if(!saved)notify("Record in memory. Retry saving before quitting.");
    },"primary");
    controls(button("Back",()=>record?host.report(s,record):host.open(s)),go);
    if (["science","metal"].includes(record?.snapshot?.runtime)) runtime.value=record.snapshot.runtime;
    runtime.onchange();
    objective.focus();
  }
  function trace(r) {
    const box=element("details");
    box.append(element("summary",(r.provider==="claude"?"Claude Code":"Codex")+" · "+r.trajectory.length+(r.trajectory.length===1?" attempt · ":" attempts · ")+Math.ceil(r.elapsed)+" s"),
      element("p",r.objective));
    for(const t of r.trajectory) {
      box.append(element("strong","Attempt "+t.attempt),element("p",t.issue||"Candidate recorded"),
        details("Plan and code",[t.plan,t.code].join("\n\n")),details("Run receipt",JSON.stringify(t.result,null,2)||"No run"));
    }
    $("fields").append(box);
  }
  return {start,trace};
}
