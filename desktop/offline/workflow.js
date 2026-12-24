"use strict";

// The plan is derived locally. Inferred imports and filenames are hints only,
// never permissions to fetch a dependency, mount a path or change the script.
window.ResearchFlow = (() => {
  function modules(script) {
    // Mask strings and comments before looking at ordinary Python imports.
    // Dynamic imports and optional dependencies still require runtime checks.
    const code=script.replace(/"""[\s\S]*?"""|\x27{3}[\s\S]*?\x27{3}|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|#[^\n]*/g," ");
    const imports=new Set();
    for (const m of code.matchAll(/(?:^|;|:)[ \t]*(?:from[ \t]+([\w.]+)[ \t]+import\b|import[ \t]+([\w., \t]+))/gm)) {
      for (const name of (m[1]||m[2]).split(",")) {
        const root=name.trim().split(/[.\s]/)[0];
        if (root) imports.add(root);
      }
    }
    return [...imports];
  }

  // Deliberately conservative. Import support in the pinned Monty build
  // doesn't guarantee every method is supported. Never escalate on failure.
  const lightweight=new Set(("csv json math statistics pathlib hashlib collections re itertools functools "+
    "datetime random decimal typing dataclasses bisect base64").split(" "));
  const thirdParty=new Set(("pandas numpy scipy matplotlib seaborn sklearn torch torchvision tensorflow "+
    "jax keras polars pyarrow PIL cv2 sympy statsmodels requests httpx transformers openai anthropic "+
    "xgboost lightgbm plotly networkx sqlalchemy yaml pydantic datasets openpyxl").split(" "));
  const titles={docker:"Docker",monty:"Monty",science:"Scientific Python",metal:"Apple GPU · Metal"};
  const aliases={sklearn:"scikit-learn",PIL:"pillow",cv2:"opencv-python",yaml:"pyyaml"};
  const normalized=name=>name.toLowerCase().replace(/[-_.]+/g,"-");
  function environment(runtime,profiles={}) {
    if(runtime==="metal") {
      const device=profiles?.metal?.device;
      return device ? {blocked:false,reason:device+" · Fixed vector and matrix operations. No Python or custom GPU programs."}
        :{blocked:true,reason:"No compatible Metal device was detected. Use a Mac with an available Metal GPU."};
    }
    if(runtime==="science") {
      const versions=Object.entries(profiles?.science?.packages||{});
      if(!profiles?.science?.image_id || !versions.length) return {blocked:true,
        reason:"Set up Scientific Python first. Start Docker and run python3 scripts/setup_science.py from your Research OS checkout, then reopen this view."};
      const packages=versions.slice(0,8).map(([k,v])=>k+" "+v).join(" · ");
      return {blocked:false,reason:packages+(versions.length>8?" · +"+(versions.length-8)+" more":"")+" · Locked Docker environment."};
    }
    return {blocked:false,reason:""};
  }
  function route(snapshot,profiles={}) {
    const entry=snapshot?.entrypoint||"experiment.py";
    const source=snapshot?.files?.find(f=>f.name===entry)?.content;
    if (typeof source!=="string" || !source.trim())
      return {runtime:"monty",blocked:true,reason:"Add a Python script to choose a runtime."};
    if(entry==="operation.json") return {runtime:"metal",...environment("metal",profiles)};
    const installed=new Set(Object.keys(profiles?.science?.packages||{}).map(normalized));
    const provides=name=>installed.has(normalized(Object.hasOwn(aliases,name)?aliases[name]:name));
    const local=new Map(snapshot.files.filter(f=>f.name.endsWith(".py")).map(f=>[f.name.slice(0,-3),f.content]));
    const required=new Set(modules(source));
    const external=[],larger=[];
    for (const name of required) {
      if (local.has(name)) {
        for (const child of modules(local.get(name))) required.add(child);
        larger.push(name);
      } else if (thirdParty.has(name)||provides(name)) external.push(name);
      else if (!lightweight.has(name)) larger.push(name);
    }
    const list=items=>items.slice(0,4).map(x=>x.slice(0,48)).join(", ");
    if (external.length) {
      const missing=external.filter(name=>!provides(name));
      const profile=environment("science",profiles);
      if (profile.blocked) return {runtime:"science",blocked:true,reason:list(external)+" · "+profile.reason};
      if(missing.length) return {runtime:"science",blocked:true,reason:"Missing from this profile · "+list(missing)+". Prepare an updated dependency lock before running."};
      return {runtime:"science",blocked:false,reason:profile.reason};
    }
    if (larger.length || /\b__import__\s*\(/.test(source)) return {runtime:"docker",blocked:false,
      reason:"Use Docker for "+(larger.length?list(larger):"dynamic imports")+". Only the Python standard library and attached files are available."};
    return {runtime:"monty",blocked:false,reason:"The detected imports look compatible with local Monty. Docker is optional."};
  }

  function plan(snapshot) {
    const {files,entrypoint="experiment.py"} = snapshot;
    if (!Array.isArray(files) || !files.length || files.length>20 ||
        files.some(f=>typeof f?.name!=="string" || typeof f.content!=="string") ||
        new Set(files.map(f=>f.name.toLowerCase())).size!==files.length)
      throw Error("Choose a script with uniquely named inputs.");
    const script=files.find(f=>f.name===entrypoint)?.content;
    if (!script?.trim()) throw Error("Provide the Python entrypoint before planning.");
    const inputs=files.map(f=>f.name);
    const outputs=[...new Set(Array.from(script.matchAll(/["']output\/([^"'\/\n\r]{1,180})["']/g),m=>m[1]))].slice(0,8);
    const metal=entrypoint==="operation.json";
    if (metal) outputs.push("result.json");
    const requirements=metal?["Metal"]:modules(script).slice(0,24);
    const step=(id,title,dependsOn,detail,extra={})=>({id,title,dependsOn,detail,status:"pending",...extra});
    return [
      step("review","Check inputs",[],inputs.join(", "),{inputs,requirements}),
      step("execute",metal?"Run the GPU operation":"Run the experiment",["review"],outputs.length?
        "Look for "+outputs.join(", "):"Capture logs and any generated files.",{inputs,outputs,requirements}),
      step("replay",metal?"Repeat the GPU operation":"Replay in a fresh sandbox",["execute"],"Reuse the exact inputs and runtime.",{outputs}),
      step("verify","Check the evidence",["execute","replay"],"Compare both runs and inspect the recorded outcomes."),
      step("synthesize","Summarize findings",["verify"],"Report the evidence, limitations and remaining questions.")
    ];
  }

  // Strip conversation, untrusted instructions and imported receipts. Pin the
  // approved bytes before the first await, including across transient retries.
  function snapshotOf(source) {
    const {entrypoint="experiment.py",timeout=20,runtime}=source;
    if (!Number.isInteger(timeout) || timeout<1 || timeout>60) throw Error("Invalid experiment timeout.");
    const files=Object.freeze(source.files.map(({name,content})=>Object.freeze({name,content})));
    return Object.freeze({entrypoint,timeout,files,...(runtime?{runtime}:{})});
  }

  function missingImport(source) {
    if(source.entrypoint==="operation.json") return null;
    const code=source.files.find(f=>f.name===source.entrypoint)?.content||"";
    if (code.includes("__future__") || code.length>63950 ||
        source.files.reduce((n,f)=>n+f.content.length,0)>127950) return null;
    const existing=modules(code);
    return ["math","statistics","csv","json","hashlib"].find(m=>
      !existing.includes(m) && !source.files.some(f=>f.name===m+".py") &&
      new RegExp("\\b"+m+"\\.\\w+").test(code))||null;
  }

  async function run(source,{execute,verify,synthesize,signal,progress=()=>{},budget={},profiles={}}) {
    const steps=plan(source);
    const decision=route(source,profiles);
    if (decision.blocked) throw Error(decision.reason);
    let snapshot=snapshotOf({...source,runtime:source.runtime??decision.runtime});
    if (!Object.hasOwn(titles,snapshot.runtime)) throw Error("Choose an available runtime.");
    if ((snapshot.runtime==="metal")!==(snapshot.entrypoint==="operation.json")) throw Error("Metal requires an operation.json entrypoint.");
    if (decision.runtime==="science" && snapshot.runtime!=="science") throw Error("The script requires the scientific environment.");
    const profile=environment(snapshot.runtime,profiles);
    if (profile.blocked) throw Error(profile.reason);
    const {maxRuns=2,maxSeconds=maxRuns*snapshot.timeout+10}=budget;
    if (![2,3].includes(maxRuns) || !Number.isSafeInteger(maxSeconds) || maxSeconds<1 || maxSeconds>2147483)
      throw Error("Set a budget for two runs or three with one transient retry, and a positive time limit.");
    if (![execute,verify,synthesize,progress].every(f=>typeof f==="function"))
      throw Error("The workflow needs execution, verification and synthesis handlers.");
    const repair=budget.repair;
    if (repair && (maxRuns!==3 || repair!==missingImport(snapshot))) throw Error("Invalid repair budget.");
    const result={first:null,replay:null,verdict:null,summary:null,steps,runs:0};
    const controller=new AbortController();
    const deadline=performance.now()+maxSeconds*1000;
    let reason;
    function stop(timeout) {
      if (reason) return;
      reason=Error(timeout?"Workflow time limit reached.":"Workflow stopped.");
      reason.name=timeout?"TimeoutError":"AbortError";
      controller.abort(reason);
    }
    const cancel=()=>stop(false);
    const timer=setTimeout(()=>stop(true),maxSeconds*1000);
    signal?.addEventListener("abort",cancel,{once:true});
    if (signal?.aborted) cancel();
    function check() {
      if (performance.now()>=deadline) stop(true);
      if (reason) throw reason;
    }
    const publish=()=>progress(structuredClone(steps));
    // Abort also releases the UI if a bridge promise never settles. The
    // executor must forward the supplied signal to its native stop operation.
    async function bounded(fn) {
      check();
      let abort;
      const interruption=new Promise((_,reject)=>{
        abort=()=>reject(reason);
        controller.signal.addEventListener("abort",abort,{once:true});
      });
      try {
        const value=await Promise.race([Promise.resolve().then(()=>{check();return fn();}),interruption]);
        check();
        return value;
      } finally {
        controller.signal.removeEventListener("abort",abort);
      }
    }
    async function perform(step,prior) {
      for (;;) {
        check();
        if (result.runs>=maxRuns) throw Error("Run budget exhausted.");
        step.attempts=(step.attempts||0)+1;
        publish();
        try {
          const receipt=await bounded(()=>{
            result.runs++;
            return execute(snapshot,prior,{signal:controller.signal,
              remainingSeconds:(deadline-performance.now())/1000,attempt:step.attempts});
          });
          if (!Number.isInteger(receipt?.exit_code) || !Array.isArray(receipt.files) || !receipt.image_id)
            throw Error("Incomplete sandbox receipt.");
          return receipt;
        } catch (err) {
          check();
          // Retry only runner failures explicitly classified by the bridge.
          // Never retry a script failure or consume the reserved replay slot.
          const transient=err?.retryable===true || ["EAGAIN","EBUSY","RUNNER_BUSY"].includes(err?.code);
          if (!transient || result.runs+(prior?0:1)>=maxRuns) throw err;
          step.detail="Runner busy. Retrying the same inputs once.";
        }
      }
    }
    try {
      for (const step of steps) {
        step.status="running";
        publish();
        check();
        if (step.id==="execute") {
          result.first=await perform(step,null);
          if (repair && result.first.exit_code===1 && result.first.stderr.trim().endsWith("NameError: name '"+repair+"' is not defined") && result.runs===1) {
            result.repair={module:repair,original:snapshot,failed:result.first};
            step.detail="Added import "+repair+" after a NameError. Checking the corrected script.";
            snapshot=snapshotOf({...snapshot,files:snapshot.files.map(f=>f.name===snapshot.entrypoint?
              {...f,content:"import "+repair+"\n"+f.content}:f)});
            result.first=await perform(step,null);
            result.corrected=snapshot;
          }
        }
        if (step.id==="replay") result.replay=await perform(step,result.first);
        if (step.id==="verify") result.verdict=await bounded(()=>verify(result.first,result.replay,snapshot));
        if (step.id==="synthesize") result.summary=await bounded(()=>synthesize(result.verdict,result.first,snapshot));
        check();
        step.status="complete";
        publish();
      }
      return result;
    } catch (cause) {
      const error=reason || Error(cause?.message || "The local workflow could not finish.",{cause});
      for (const step of steps) {
        if (step.status==="running") step.status=reason?"stopped":"failed";
        if (step.status==="pending") step.status="blocked";
      }
      error.partial=result;
      try { publish(); } catch { /* Preserve the original failure. */ }
      throw error;
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener("abort",cancel);
    }
  }
  return Object.freeze({plan,route,run,missingImport,environment,titles:Object.freeze(titles)});
})();
