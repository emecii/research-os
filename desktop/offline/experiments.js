"use strict";

// Keep snapshots and untrusted output in the local vault. No conversation,
// provider, board or publication bridge is involved in a sandbox run.
function studioExperiments(ui) {
  const {$,button,element,line,sheet,field,controls,explain,details,call,changed,
    draw,current,uuid,notify,busy} = ui;
  const bytes = text => new TextEncoder().encode(text).length;
  const count = (n,unit) => n+" "+unit+(n===1?"":"s");
  const example = 'from pathlib import Path\n\nvalues = [2, 4, 6]\nmean = sum(values) / len(values)\nprint(f"Mean = {mean}")\nPath("output/mean.txt").write_text(str(mean))\n';
  let running = false;

  function validate(data) {
    const {files,entrypoint="experiment.py",timeout=20} = data || {};
    if (!Array.isArray(files) || !files.length || files.length>20)
      throw Error("Choose a JSON package with a Python script and up to 19 input files.");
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
    if (typeof entrypoint!=="string" || !entrypoint.endsWith(".py") ||
        !files.some(f=>f.name===entrypoint && f.content.trim()))
      throw Error("Include a nonempty Python entrypoint in the package.");
    // Do not forward arbitrary package fields, image selectors or host paths.
    return {entrypoint,timeout,files:files.map(({name,content})=>({name,content}))};
  }

  function differences(a,b) {
    const changed=[];
    for (const key of ["image_digest","image_id","platform","exit_code","stdout","stderr"])
      if (a[key]!==b[key]) changed.push(key.replaceAll("_"," "));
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

  function report(s,record) {
    const {result:r,snapshot}=record;
    sheet("Experiment results");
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
    if (r.stdout) card.append(element("pre",r.stdout,"handoff-preview experiment-stdout"));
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
      const text=["## "+record.name,(success?"Completed":"Failed")+" · "+r.platform+" · "+r.duration_ms+" ms",
        "Run "+record.id,record.replayOf?(record.match?"Matched replay of ":"Differed from ")+record.replayOf:"",
        ...r.files.map(f=>f.name+" · SHA-256 "+f.sha256)].filter(Boolean).join("\n\n");
      s.messages.push({id:uuid(),at:new Date().toISOString(),role:"note",text,experimentId:record.id});
      const ok=await changed(s);
      draw(false);
      report(s,record);
      if (!ok) notify("Note held in memory. Retry saving before closing.");
    });
    attach.disabled=attached;
    controls(button("Experiments",()=>open(s)),attach,button("Export run…",async()=>{
      await call("exportExperiment",{notebook:s.id,id:record.id});
    }),button("Replay exact run",()=>run(s,record.name,snapshot,record),"primary"));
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
    const row=line(importButton,element("small",draft?"Review the extracted code before running.":"Or edit the Python example below."),picker);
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
    const script=field("Python script",draft?.blocks[0]||example,true,128000);
    script.className="experiment-editor";
    script.rows=8;
    const timeout=field("Time limit in seconds","20");
    timeout.type="number";timeout.min=1;timeout.max=60;
    const files=element("div","","local-batch");
    $("fields").append(files);
    explain("Local Docker · Python standard library · 1 CPU · 256 MiB · No network or host folders. Write up to eight text artifacts to output/ (32,000 bytes total).");
    let entrypoint="experiment.py", inputs=[], imported=null;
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
      start.disabled=importButton.disabled=addInput.disabled=true;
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
      finally { start.disabled=importButton.disabled=addInput.disabled=false; }
    };
    const start=button("Run in sandbox",async()=>{
      if (!name.value.trim()) throw Error("Name the experiment first.");
      // Preserve original line endings on import when the editor is untouched.
      const content=imported && script.value===imported.display?imported.content:script.value;
      const snapshot=validate({entrypoint,timeout:Number(timeout.value),files:[{name:entrypoint,content},...inputs]});
      await run(s,name.value.trim(),snapshot);
    },"primary");
    picker.onchange=async()=>{
      const file=picker.files[0];
      if (!file) return;
      picker.value="";
      start.disabled=importButton.disabled=addInput.disabled=true;
      try {
        if (file.size>2000000) throw Error("Choose a package under 2 MB.");
        const data=JSON.parse(await file.text());
        const snapshot=validate(data);
        if (!picker.isConnected || current()!==s) return;
        entrypoint=snapshot.entrypoint;
        inputs=snapshot.files.filter(f=>f.name!==entrypoint);
        const content=snapshot.files.find(f=>f.name===entrypoint).content;
        name.value=(typeof data.name==="string" && data.name.trim() || file.name).slice(0,180);
        script.value=content;
        imported={display:script.value,content};
        timeout.value=String(snapshot.timeout);
        if (choice) choice.parentElement.hidden=true;
        showInputs();
        $("problem").textContent="";
      } catch (err) {
        if (picker.isConnected) notify(err instanceof SyntaxError?"Choose a valid experiment JSON file.":err);
      } finally {
        start.disabled=importButton.disabled=false;
      }
    };
    if (s.experiments?.length) {
      const history=element("details");
      history.append(element("summary","Previous runs ("+s.experiments.length+")"));
      for (const record of s.experiments) {
        const item=button("",()=>report(s,record),"inbox-card");
        item.append(element("strong",record.name),element("small",new Date(record.at).toLocaleString()),
          element("span",record.result.exit_code!==0?"Failed":record.match===false?"Mismatch":record.match?"Matched":"Complete","task-status"));
        history.append(line(item));
      }
      $("fields").append(history);
    }
    controls(start);
  }

  function render(s,host) {
    const latest=s.experiments?.[0];
    if (latest) host.append(button(count(s.experiments.length,"experiment run")+" · View latest",
      ()=>report(s,latest),"task-strip experiment-strip"));
  }
  return {open,render,offer,report};
}
