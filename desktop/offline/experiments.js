"use strict";

// Keep snapshots and untrusted output in the local vault. No conversation,
// provider, board or publication bridge is involved in a sandbox run.
function studioExperiments(ui) {
  const {$,button,element,line,sheet,field,controls,explain,details,call,changed,
    draw,current,uuid,notify,busy} = ui;
  const bytes = text => new TextEncoder().encode(text).length;
  const count = (n,unit) => n+" "+unit+(n===1?"":"s");
  const example = 'from pathlib import Path\n\nvalues = [2, 4, 6]\nmean = sum(values) / len(values)\nprint(f"Mean = {mean}")\nPath("output/mean.txt").write_text(str(mean))\n';
  const gpuExample=JSON.stringify({operation:"subtract",a:[7,6,5],b:[3,2,1]},null,2);
  let running = false;
  const auto=studioAutoLab(ui,{report,open,locked:()=>running,setRunning:value=>{running=value;}});

  function validate(data) {
    const {files,entrypoint="experiment.py",timeout=20} = data || {};
    if (!Array.isArray(files) || !files.length || files.length>20)
      throw Error("Choose a package with Python or a Metal operation and up to 19 input files.");
    if (!Number.isInteger(timeout) || timeout<1 || timeout>60)
      throw Error("Use a time limit between 1 and 60 seconds.");
    const names=new Set([".","..","output"]);
    let total=0;
    for (const item of files) {
      const {name,content}=item || {};
      if (typeof name!=="string" || !name || name!==name.trim() || name.length>180 ||
          bytes(name)>255 || /[\\/:\u0000-\u001f]/.test(name) || names.has(name.toLowerCase()))
        throw Error("Use unique, flat filenames. The output folder is reserved.");
      names.add(name.toLowerCase());
      if (typeof content!=="string" || content.includes("\0") || [...content].length>64000)
        throw Error("Each file must contain up to 64,000 characters of UTF-8 text.");
      total+=[...content].length;
    }
    if (total>128000) throw Error("The combined experiment exceeds 128,000 characters.");
    if (typeof entrypoint!=="string" || (!entrypoint.endsWith(".py") && entrypoint!=="operation.json") ||
        !files.some(f=>f.name===entrypoint && f.content.trim()))
      throw Error("Include a Python entrypoint or operation.json.");
    const runtime=data.runtime??data.record?.result?.runtime??data.expected?.runtime;
    if (runtime!==undefined && (!Object.hasOwn(ResearchFlow.titles,runtime) ||
        (runtime==="metal")!==(entrypoint==="operation.json"))) throw Error("Runtime and entrypoint must match.");
    // Never accept image selectors or host paths from imported packages.
    return {entrypoint,timeout,...(runtime?{runtime}:entrypoint==="operation.json"?{runtime:"metal"}:{}),files:files.map(({name,content})=>({name,content}))};
  }

  function differences(a,b) {
    const changed=[];
    for (const key of ["image_digest","image_id","platform","exit_code","stdout","stderr"])
      if (a[key]!==b[key]) changed.push(key.replaceAll("_"," "));
    if (!ResearchEvidence.sameRuntime(a,b) && !changed.length) changed.push("execution environment");
    const artifacts=result=>JSON.stringify(result.files.map(f=>[f.name,f.sha256,f.content]).sort());
    if (artifacts(a)!==artifacts(b)) changed.push("artifacts");
    return changed;
  }

  async function run(s,name,snapshot,original) {
    if (running || busy() || s!==current()) throw Error("Finish the current run before starting another.");
    const payload=validate(snapshot);
    if (original) {
      if (!original.result.image_id) throw Error("The original image ID is unavailable.");
      payload.image_id=original.result.image_id;
      if (original.snapshot.runtime) payload.runtime=original.snapshot.runtime;
    }
    const fields=$("fields"), buttons=$("controls");
    const previous=[...buttons.childNodes];
    const status=element("strong","Waiting for local approval…");
    status.setAttribute("role","status");
    const stop=button("Stop run",async()=>{
      stop.disabled=true;
      status.textContent="Stopping the sandbox…";
      await call("cancel");
    },"danger");
    running=true;
    fields.inert=true;
    $("close").disabled=true;
    $("problem").textContent="";
    buttons.replaceChildren(status,stop);
    const started=Date.now();
    const timer=setInterval(()=>{
      if (!stop.disabled) status.textContent="Sandbox request · "+Math.floor((Date.now()-started)/1000)+" s elapsed";
    },1000);
    let record, saved;
    try {
      const result=await call("experiment",payload);
      if (!Number.isInteger(result?.exit_code) || !Array.isArray(result.files) || !result.image_id)
        throw Error("The sandbox did not return a complete run record.");
      const diff=original?differences(original.result,result):null;
      record={id:uuid(),at:new Date().toISOString(),name,snapshot,result,
        replayOf:original?.id||null,match:diff===null?null:!diff.length,differences:diff};
      (s.experiments ||= []).unshift(record);
      stop.disabled=true;
      status.textContent="Saving run…";
      saved=await changed(s);
    } finally {
      clearInterval(timer);
      running=false;
      fields.inert=false;
      $("close").disabled=false;
      buttons.replaceChildren(...previous);
    }
    draw(false);
    report(s,record);
    if (!saved) notify("Run held in memory. Retry saving before closing Studio.");
  }

  function preview(s,name,input,expected=null,back=null,onComplete=null) {
    const core=validate(input);
    const metal=core.entrypoint==="operation.json";
    let profiles={},route=ResearchFlow.route(core);
    const recorded=core.runtime||expected?.runtime;
    const snapshot={...core,runtime:recorded||route.runtime};
    const steps=ResearchFlow.plan(snapshot);
    sheet("Verification plan");
    const intro=element("section","","flow-intro");
    intro.append(element("small","LOCAL WORKFLOW"),element("h3",name),
      element("p",expected?"Compare a new run and its replay against the supplied record. Prior claims are unverified.":"Run twice from the same inputs, then summarize the evidence."));
    $("fields").append(intro);
    const options=element("label","Execution environment");
    const engine=element("select");
    const autoOption=new Option("Automatic · "+ResearchFlow.titles[route.runtime],"auto");
    engine.append(autoOption);
    if(!metal) engine.append(new Option("Monty · lightweight Python","monty"),new Option("Docker · Python standard library","docker"),
      new Option("Scientific Python","science"));
    engine.value=recorded&&!metal?recorded:"auto";
    options.append(engine);
    $("fields").append(options);
    const note=element("small",route.reason);
    $("fields").append(note);
    const list=element("ol","","flow-steps");
    function paint(items) {
      list.replaceChildren(...items.map((step,i)=>{
        const row=element("li");
        row.dataset.state=step.status;
        const copy=element("div");
        copy.append(element("strong",step.title),element("small",step.detail));
        row.append(element("span",step.status==="complete"?"✓":String(i+1)),copy,
          element("small",step.status==="pending"?"":step.status));
        return row;
      }));
    }
    paint(steps);
    $("fields").append(list);
    const source=element("details");
    source.append(element("summary","Review code and inputs · "+core.files.length+" files"));
    for (const f of core.files) source.append(details(f.name,f.content));
    $("fields").append(source);
    const repair=expected?null:ResearchFlow.missingImport(core);
    const maxRuns=repair?3:2;
    if (repair) explain("If "+repair+" is undefined, Studio may add only “import "+repair+"”, then retry and replay. Both versions stay in the record.");
    const limit=maxRuns*core.timeout+10;
    const limits=element("p","Up to "+maxRuns+" runs · "+core.timeout+" s each · "+limit+" s total · No provider calls or network","flow-limit");
    $("fields").append(limits);
    let checked=false;
    function configure() {
      route=ResearchFlow.route(core,profiles);
      autoOption.textContent="Automatic · "+ResearchFlow.titles[route.runtime];
      snapshot.runtime=engine.value==="auto"?route.runtime:engine.value;
      const state=ResearchFlow.environment(snapshot.runtime,profiles);
      const mismatch=route.runtime==="science" && snapshot.runtime!=="science";
      const waiting=!checked && (["science","metal"].includes(snapshot.runtime) || route.runtime==="science");
      note.textContent=waiting?"Checking local resources…":mismatch?"Choose Scientific Python for this script.":
        state.reason && !route.blocked?state.reason:engine.value==="auto"||route.blocked?route.reason:
        "This selection stays fixed throughout the run and replay.";
      if(!waiting && !state.blocked && expected?.image_id && snapshot.runtime==="science" && expected.image_id!==profiles.science.image_id)
        note.textContent+=" The sender used a different image. This will be a cross-environment check.";
      begin.disabled=waiting||route.blocked||state.blocked||mismatch;
      engine.disabled=metal;
    }
    async function refreshProfile() {
      configure();
      if (checked || (![route.runtime,snapshot.runtime].some(type=>["science","metal"].includes(type)) &&
          !(engine.value==="auto" && route.runtime==="docker"))) return;
      begin.disabled=true;
      profiles=await call("computeProfiles").catch(()=>null)||{};
      checked=true;
      if (engine.isConnected&&!running) configure();
    }
    engine.onchange=refreshProfile;
    const begin=button("Run & verify",async()=>{
      if (running || busy() || current()!==s) throw Error("Finish the current run first.");
      running=true;
      $("close").disabled=engine.disabled=begin.disabled=true;
      $("problem").textContent="";
      const ctrl=new AbortController();
      let token,timer,outcome,err;
      const buttons=$("controls"),old=[...buttons.childNodes];
      const status=element("strong","Waiting for approval…");
      status.setAttribute("role","status");
      const stop=button("Stop workflow",()=>ctrl.abort(),"danger");
      buttons.replaceChildren(status,stop);
      try {
        token=await call("approveWorkflow",repair?{...snapshot,repair}:snapshot);
        const started=Date.now();
        const tick=()=>{status.textContent=Math.floor((Date.now()-started)/1000)+" / "+limit+" s";};
        tick(); timer=setInterval(tick,1000);
        outcome=await ResearchFlow.run(snapshot,{
          profiles,signal:ctrl.signal,budget:{maxRuns,maxSeconds:limit,repair},progress:paint,
          execute:async(_,prior,{signal})=>{
            const cancel=()=>call("cancel").catch(()=>{});
            signal.addEventListener("abort",cancel,{once:true});
            try { return await call("workflowRun",{token}); }
            finally { signal.removeEventListener("abort",cancel); }
          },
          verify:(a,b,data)=>ResearchEvidence.verify(a,b,{...data,expected}),
          synthesize:ResearchEvidence.synthesize
        });
      } catch(e) {
        err=e; outcome=e.partial;
      } finally {
        clearInterval(timer);
        if (token) await call("endWorkflow",{token}).catch(()=>{});
        running=false;
        $("close").disabled=false;configure();
        buttons.replaceChildren(...old);
      }
      if (!outcome?.first) throw err||Error("No run record was produced.");
      const {first,replay,summary,verdict,steps:history}=outcome;
      const record={id:uuid(),at:new Date().toISOString(),name,snapshot:{...(outcome.corrected||snapshot)},result:first,repair:outcome.repair||null,
        replay,summary,verdict,steps:history,interrupted:err?.message||null,
        match:replay?differences(first,replay).length===0:null};
      (s.experiments ||= []).unshift(record);
      const saved=await changed(s);
      draw(false);
      if (onComplete && saved) return onComplete(record);
      report(s,record);
      if (!saved) notify("Record held in memory. Retry saving before quitting.");
    },"primary");
    refreshProfile();
    controls(button("Back",()=>back?back():open(s)),begin);
  }

  function handoff(s,record) {
    sheet("Request a review");
    const brief=field("What should the recipient check?",
      "Reproduce the results from the supplied inputs. Check the method and assumptions independently, then return your findings and any discrepancies.",true,1600);
    brief.rows=3;
    explain("Send the code, selected inputs and receipt to one lab member for a live review. For an offline handoff, save the file and ask the recipient to use Experiments → Import JSON.");
    const manifest=element("details");
    manifest.append(element("summary","Included · "+record.snapshot.files.length+" source files, logs, results and verification history"));
    for (const file of record.snapshot.files) manifest.append(details(file.name,file.content));
    manifest.append(details("Run and evidence",JSON.stringify({...record,snapshot:undefined},null,2)));
    $("fields").append(manifest);
    explain("Saved files include the full run history and are unencrypted. Live review shares only the final run and your brief. Check all files for sensitive data.");
    controls(button("Back",()=>report(s,record)),button("Send to lab member",()=>ui.liveReview(s,record,brief.value.trim())),button("Save handoff…",async()=>{
      if (!brief.value.trim()) throw Error("Describe the review first.");
      if (await call("exportExperiment",{notebook:s.id,id:record.id,brief:brief.value.trim()})) report(s,record);
    },"primary"));
  }

  function report(s,record) {
    const {result:r,snapshot}=record;
    sheet(record.summary?"Research synthesis":"Experiment results");
    if (record.trajectory) auto.trace(record);
    if (record.repair) {
      explain("Original attempt failed. Studio added import "+record.repair.module+(record.repair.failed===r?" before interruption.":" for the retry."));
      $("fields").append(details("Original attempt",JSON.stringify(record.repair,null,2)));
    }
    if (record.interrupted) explain("Incomplete workflow · "+record.interrupted);
    if (record.summary) {
      const finding=element("section","","flow-intro");
      finding.append(element("small","LOCAL EVIDENCE REVIEW"),renderResearchText(record.summary));
      $("fields").append(finding);
      const trace=element("details");
      trace.append(element("summary","Workflow · "+record.steps.length+" stages"));
      for (const step of record.steps) trace.append(element("p",step.title+" · "+step.status));
      trace.append(element("p","Runtime · "+snapshot.runtime+" · "+(record.match?"Both runs matched":"Runs differed")));
      if (record.verdict) trace.append(details("Verification record",JSON.stringify(record.verdict,null,2)));
      if (record.replay) trace.append(details("Replay receipt",JSON.stringify(record.replay,null,2)));
      $("fields").append(trace);
    }
    const card=element("section","","local-result experiment-report");
    const success=r.exit_code===0;
    card.append(element("h3",record.name),element("strong",
      (success?"Completed":"Failed · exit "+r.exit_code)+" · "+r.duration_ms+" ms · "+count(r.files.length,"artifact")));
    if (record.replayOf) {
      const verdict=record.match ? (success?"Replay matched":"Same failure on replay"):
        "Replay differed in "+record.differences.join(", ");
      card.append(element("strong",verdict,"experiment-verdict"));
    }
    card.append(element("time",new Date(record.at).toLocaleString()+" · "+r.platform));
    if (r.runtime==="metal") {
      const timing=Number.isFinite(r.gpu_ms)?" · "+Number(r.gpu_ms.toFixed(4))+" ms GPU":"";
      card.append(element("strong","Metal · "+r.device),
        element("small",r.operation+" · "+r.precision+timing));
    }
    if (r.runtime==="science" && r.packages) {
      const deps=Object.entries(r.packages);
      card.append(element("strong","Scientific Python · "+count(deps.length,"package")),
        details("Locked versions",deps.map(([k,v])=>k+" "+v).join("\n")));
    }
    if (r.stdout && record.summary) card.append(details("Execution log",r.stdout));
    else if (r.stdout) card.append(element("pre",r.stdout,"handoff-preview experiment-stdout"));
    if (r.stderr) {
      const errors=details("Standard error",r.stderr);
      errors.open=!success;
      card.append(errors);
    }
    $("fields").append(card);
    if (r.files.length) $("fields").append(element("strong","Captured artifacts"));
    for (const f of r.files) {
      const item=details(f.name+" · "+bytes(f.content)+" bytes",f.content);
      item.append(element("small","SHA-256 · "+f.sha256));
      $("fields").append(item);
    }
    const source=element("details");
    source.append(element("summary","Run record · "+snapshot.entrypoint+" · "+snapshot.timeout+" s limit"),
      element("pre","Pinned image · "+r.image_digest+"\nImage ID · "+r.image_id+"\nRun ID · "+record.id+
        (record.replayOf?"\nReplayed from · "+record.replayOf:"")));
    for (const f of snapshot.files) source.append(details(f.name,f.content+"\n\nSHA-256 · "+r.input_sha256[f.name]));
    $("fields").append(source);
    explain("Replay compares the runtime, exit code, logs and artifacts. Matching output alone does not validate the research.");
    const attached=s.messages.some(m=>m.experimentId===record.id);
    const attach=button(attached?"Added to notebook":"Add to notebook",async()=>{
      if (s.messages.some(m=>m.experimentId===record.id)) return;
      const text=["## "+record.name,record.summary,(success?"Completed":"Failed")+" · "+r.platform+" · "+r.duration_ms+" ms",
        "Run "+record.id,record.replayOf?(record.match?"Matched replay of ":"Differed from ")+record.replayOf:"",
        ...r.files.map(f=>f.name+" · SHA-256 "+f.sha256)].filter(Boolean).join("\n\n");
      s.messages.push({id:uuid(),at:new Date().toISOString(),role:"note",text,experimentId:record.id});
      const ok=await changed(s);
      draw(false);
      report(s,record);
      if (!ok) notify("Note held in memory. Retry saving before closing.");
    });
    attach.disabled=attached;
    controls(button("Experiments",()=>open(s)),button("Follow-up experiment",()=>auto.start(s,{record})),attach,button("Export run…",async()=>{
      await call("exportExperiment",{notebook:s.id,id:record.id});
    }),button("Request review",()=>handoff(s,record)),button("Replay exact run",()=>run(s,record.name,snapshot,record)),
      button("Plan & verify",()=>preview(s,record.name,snapshot,r,()=>report(s,record)),"primary"));
  }

  // Only explicitly tagged Python blocks qualify. Opening a draft never runs it.
  function offer(s,host,text,title) {
    if (!/python|\bpy\b/i.test(text)) return;
    const blocks=window.markdownit({maxNesting:24}).parse(text,{})
      .filter(t=>t.type==="fence" && /^(python3?|py)$/i.test(t.info.trim()) && t.content.trim())
      .map(t=>t.content);
    if (blocks.length) host.append(button("Prepare experiment",()=>open(s,{title,blocks}),"quiet"));
  }

  function open(s,draft=null) {
    if (running) return;
    sheet("Local experiment");
    const picker=element("input");
    picker.type="file"; picker.accept=".json,application/json"; picker.hidden=true; picker.id="experiment-file";
    const importButton=button("Import JSON…",()=>picker.click());
    const row=line(button("Autonomous experiment",()=>auto.start(s,{files:inputs}),"primary"),importButton,element("small",draft?"Review the extracted code before running.":"Or edit the Python example below."),picker);
    $("fields").append(row);
    const name=field("Experiment name",draft?.title?.slice(0,180)||"Sample mean",false,180);
    let choice;
    if (draft?.blocks.length>1) {
      choice=element("select");
      const group=element("label","Python block");
      draft.blocks.forEach((block,i)=>choice.add(new Option((i+1)+". "+block.trim().split("\n")[0].slice(0,68),String(i))));
      group.append(choice);
      $("fields").append(group);
    }
    const modeLabel=element("label","Program type");
    const mode=element("select");
    mode.append(new Option("Python","python"),new Option("Apple GPU · Metal operation","metal"));
    modeLabel.append(mode);
    $("fields").append(modeLabel);
    const script=field("Python script",draft?.blocks[0]||example,true,128000);
    script.className="experiment-editor";
    script.rows=8;
    const timeout=field("Time limit in seconds","20");
    timeout.type="number";timeout.min=1;timeout.max=60;
    const files=element("div","","local-batch");
    $("fields").append(files);
    const guide=element("p");
    $("fields").append(guide);
    let entrypoint="experiment.py", inputs=[], imported=null;
    const programs={metal:gpuExample,python:script.value};
    function showMode() {
      const metal=mode.value==="metal";
      script.parentElement.firstChild.textContent=metal?"Metal operation JSON":"Python script";
      guide.textContent=metal?"Use add, subtract, multiply or matmul. For matrices supply shape [m,k,n]. Each vector can reference selected JSON inputs. The operation runs on your local GPU.":
        "Plan & verify chooses a runtime and checks a fresh replay. Scientific imports use your locked Docker profile. Write up to eight text artifacts to output/ (32,000 bytes total).";
      if (choice) choice.parentElement.hidden=metal||!!imported;
    }
    showMode();
    mode.onchange=()=>{
      const metal=mode.value==="metal";
      programs[metal?"python":"metal"]=script.value;
      script.value=programs[mode.value];
      entrypoint=metal?"operation.json":"experiment.py";
      imported=null;
      $("handoff-notice")?.remove();
      showMode();showInputs();
    };
    if (choice) {
      let previous=0;
      const edits=draft.blocks.slice();
      choice.onchange=()=>{
        edits[previous]=script.value;
        previous=Number(choice.value);
        script.value=edits[previous];
      };
    }
    const inputPicker=element("input");
    inputPicker.type="file";inputPicker.hidden=true;inputPicker.id="experiment-input";
    const addInput=button("Add input file…",()=>inputPicker.click());
    row.insertBefore(addInput,row.querySelector("small"));
    row.append(inputPicker);
    function showInputs() {
      files.replaceChildren(...inputs.map(f=>{
        const view=details(f.name+" · "+bytes(f.content)+" bytes",f.content);
        view.append(button("Remove input",()=>{inputs=inputs.filter(item=>item!==f);showInputs();}));
        return view;
      }));
      row.querySelector("small").textContent=entrypoint+" · "+count(inputs.length,"input file");
    }
    inputPicker.onchange=async()=>{
      const file=inputPicker.files[0];
      inputPicker.value="";
      if (!file) return;
      plan.disabled=start.disabled=importButton.disabled=addInput.disabled=true;
      try {
        if (file.size>256000) throw Error("Choose a UTF-8 file up to 64,000 characters.");
        const content=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
        if (!inputPicker.isConnected || current()!==s) return;
        const next=[...inputs,{name:file.name,content}];
        validate({entrypoint,files:[{name:entrypoint,content:script.value},...next]});
        inputs=next;
        showInputs();
        $("problem").textContent="";
      } catch (err) { if (inputPicker.isConnected) notify(err); }
      finally { plan.disabled=start.disabled=importButton.disabled=addInput.disabled=false; }
    };
    function draftSnapshot() {
      if (!name.value.trim()) throw Error("Name the experiment first.");
      const content=imported && script.value===imported.display?imported.content:script.value;
      return validate({entrypoint,runtime:imported?.runtime,timeout:Number(timeout.value),files:[{name:entrypoint,content},...inputs]});
    }
    const plan=button("Plan & verify",()=>{
      const snapshot=draftSnapshot();
      const expected=imported?.expected;
      const original=[...$("fields").childNodes];
      preview(s,name.value.trim(),snapshot,expected,()=>{
        sheet("Local experiment");
        $("fields").append(...original);
        controls(start,plan);
      });
    },"primary");
    const start=button("Run in sandbox",async()=>{
      const job=draftSnapshot();
      if (!job.runtime) {
        const route=ResearchFlow.route(job);
        if (route.runtime==="science") job.runtime="science";
      }
      await run(s,name.value.trim(),job);
    });
    picker.onchange=async()=>{
      const file=picker.files[0];
      if (!file) return;
      picker.value="";
      plan.disabled=start.disabled=importButton.disabled=addInput.disabled=true;
      try {
        if (file.size>2000000) throw Error("Choose a package under 2 MB.");
        const data=JSON.parse(await file.text());
        const snapshot=validate(data?.operation&&!data.files?{runtime:"metal",entrypoint:"operation.json",
          files:[{name:"operation.json",content:JSON.stringify(data,null,2)},...inputs]}:data);
        if (!picker.isConnected || current()!==s) return;
        entrypoint=snapshot.entrypoint;
        inputs=snapshot.files.filter(f=>f.name!==entrypoint);
        const content=snapshot.files.find(f=>f.name===entrypoint).content;
        name.value=(typeof data.name==="string" && data.name.trim() || file.name).slice(0,180);
        script.value=content;
        imported={display:script.value,content,expected:data.record?.result,runtime:snapshot.runtime};
        mode.value=entrypoint==="operation.json"?"metal":"python";
        showMode();
        $("handoff-notice")?.remove();
        if (imported.expected) {
          const box=element("section","","flow-intro");
          box.id="handoff-notice";
          box.append(element("small","INCOMING REVIEW · UNVERIFIED"));
          if (typeof data.handoff?.brief==="string") box.append(element("p",data.handoff.brief.slice(0,1600)));
          box.append(element("p","Check the code first. Plan & verify compares new results with the sender’s record."));
          row.after(box);
        }
        timeout.value=String(snapshot.timeout);
        if (choice) choice.parentElement.hidden=true;
        showInputs();
        $("problem").textContent="";
      } catch (err) {
        if (picker.isConnected) notify(err instanceof SyntaxError?"Choose a valid experiment JSON file.":err);
      } finally {
        plan.disabled=start.disabled=importButton.disabled=addInput.disabled=false;
      }
    };
    if (s.experiments?.length) {
      const history=element("details");
      history.append(element("summary","Previous runs ("+s.experiments.length+")"));
      for (const record of s.experiments) {
        const item=button("",()=>report(s,record),"inbox-card");
        item.append(element("strong",record.name),element("small",new Date(record.at).toLocaleString()),
          element("span",record.interrupted?"Incomplete":record.passed===false||record.verdict?.ok===false?"Review needed":record.result.exit_code!==0?"Failed":record.match===false?"Mismatch":record.match?"Matched":"Complete","task-status"));
        history.append(line(item));
      }
      $("fields").append(history);
    }
    controls(start,plan);
  }

  function render(s,host) {
    const latest=s.experiments?.[0];
    if (latest) host.append(button(count(s.experiments.length,"experiment run")+" · View latest",
      ()=>report(s,latest),"task-strip experiment-strip"));
  }
  return {open,render,offer,report,preview};
}
