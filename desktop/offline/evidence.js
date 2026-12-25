"use strict";

// Independent receipt checks. No runner, provider or notebook access.
window.ResearchEvidence = (() => {
  const bytes = new TextEncoder();
  const isHash = value => typeof value === "string" && /^[a-f0-9]{64}$/.test(value);
  const equal = (a,b) => {
    if (a === b) return true;
    if (!a || !b || typeof a !== "object" || typeof b !== "object" || Array.isArray(a)!==Array.isArray(b)) return false;
    return Object.keys(a).length===Object.keys(b).length &&
      Object.keys(a).every(key=>Object.hasOwn(b,key) && equal(a[key],b[key]));
  };
  async function hashes(files) {
    if (!Array.isArray(files)) throw Error("Missing file list.");
    const seen = new Set();
    const pairs = await Promise.all(files.map(async ({name,content})=>{
      if (typeof name!=="string" || !name || seen.has(name.toLowerCase()) || typeof content!=="string")
        throw Error("Malformed or duplicate file.");
      seen.add(name.toLowerCase());
      const hash = await crypto.subtle.digest("SHA-256",bytes.encode(content));
      return [name,Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,"0")).join("")];
    }));
    return Object.fromEntries(pairs);
  }

  const arms = ["K","K+V"];
  const states = ["6/2","101/1","6/3","101/2","101/3"];
  function isBank(script,ledger) {
    if (script.includes("dataset/Bank/telemetry/") && script.includes("K+V") && script.includes("ledger.json")) return true;
    if (!ledger) return false;
    try {
      const records = JSON.parse(ledger.content);
      return Array.isArray(records) && records.some(t=>t && arms.includes(t.arm) &&
        ["row","step","attempt","prefix_ok","candidate_sha256","prompt_sha256","replay_sha256"].every(k=>Object.hasOwn(t,k)));
    } catch { return false; }
  }
  function csvCell(value) {
    const text = typeof value==="boolean" ? (value?"True":"False") : String(value);
    return /[",\r\n]/.test(text)?'"'+text.replaceAll('"','""')+'"':text;
  }
  function score(records) {
    if (!Array.isArray(records) || records.length!==20) throw Error("Expected twenty paired attempts.");
    const seen = new Set(), prompts = new Map(), repairs = new Map(), readsByRecord = new Map();
    const summary = {};
    for (const arm of arms) {
      repairs.set(arm,new Set());
      summary[arm]={first:0,revised:0,within:0,clean_exits:0,correct_reads:0,generated:0};
    }
    const lines = ["row,step,arm,attempt,exit_ok,correct_read,repaired,outcome,error,generated,candidate_sha256"];
    for (const t of records) {
      const {row,step,arm,attempt,generated,success,reads,error,review} = t;
      const state = row+"/"+step, key = state+"/"+arm+"/"+attempt;
      if (!Number.isInteger(row) || !Number.isInteger(step) || !states.includes(state) ||
          !arms.includes(arm) || ![1,2].includes(attempt) || seen.has(key)) throw Error("Invalid or repeated attempt.");
      seen.add(key);
      if (!["candidate","prompt","execution","replay","record"].every(k=>isHash(t[k+"_sha256"])) ||
          t.execution_sha256!==t.replay_sha256 || t.matched!==true || t.prefix_ok!==true)
        throw Error("Invalid candidate provenance or replay.");
      if (!Number.isInteger(generated) || generated<0 || generated>2048 || typeof success!=="boolean" ||
          !Array.isArray(reads) || reads.some(path=>typeof path!=="string") || typeof error!=="string")
        throw Error("Invalid candidate observation or token count.");
      if (attempt===1) {
        if (prompts.has(state) && prompts.get(state)!==t.prompt_sha256) throw Error("First prompts differ.");
        prompts.set(state,t.prompt_sha256);
      }
      const path = "dataset/Bank/telemetry/"+(row===6?
        "2021_03_06/metric/metric_container.csv":"2021_03_24/metric/metric_app.csv");
      const correct = reads.length===1 && reads[0]===path;
      readsByRecord.set(t,correct);
      if (success && correct && !["verified operation","operation not established"].includes(review))
        throw Error("Missing operation review.");
      const outcome = !success?"execution error":!correct?"wrong or unverified date":review;
      const repaired = outcome==="verified operation";
      const count = summary[arm];
      if (repaired) {
        repairs.get(arm).add(state);
        count[attempt===1?"first":"revised"]++;
        count.within=repairs.get(arm).size;
      }
      count.clean_exits+=Number(success);
      count.correct_reads+=Number(correct);
      count.generated+=generated;
      lines.push([row,step,arm,attempt,success,correct,repaired,outcome,
        [...error.split(":")[0]].slice(0,64).join(""),generated,t.candidate_sha256].map(csvCell).join(","));
    }
    const transitions={};
    for (const arm of arms) {
      const counts={changed:0,changedError:0,clean:0,correctReads:0};
      for (const state of states) {
        const [a,b]=[1,2].map(n=>records.find(t=>t.arm===arm && t.attempt===n && t.row+"/"+t.step===state));
        counts.changed+=Number(a.candidate_sha256!==b.candidate_sha256);
        counts.changedError+=Number(!a.success && !b.success && a.error.split(":")[0]!==b.error.split(":")[0]);
        counts.clean+=Number(b.success);
        counts.correctReads+=Number(readsByRecord.get(b));
      }
      transitions[arm]=counts;
    }
    return {summary,transitions,csv:lines.join("\r\n")+"\r\n"};
  }

  const runtime = r => r.runtime ?? (r.image_id?.startsWith("monty:")?"monty":"docker");
  const sameRuntime = (a,b) => runtime(a)===runtime(b) &&
    ["image_id","image_digest","platform"].every(k=>a[k]===b[k]) &&
    (runtime(a)!=="metal" || ["device","precision","operation"].every(k=>a[k]===b[k])) &&
    (runtime(a)!=="science" || equal(a.packages,b.packages));
  const sameOutput = (a,b) => ["exit_code","stdout","stderr"].every(k=>a[k]===b[k]) &&
    equal(Object.fromEntries(a.files.map(f=>[f.name,f.content])),Object.fromEntries(b.files.map(f=>[f.name,f.content])));

  async function verify(first,replay,snapshot) {
    const checks = [], manifest = {inputs:{},outputs:{}};
    const check = (label,ok,detail) => checks.push({label,ok:Boolean(ok),detail});
    let same=false, reproducible=false, crossRuntime=false, bank=null, transitions=null, science="unverified";
    try {
      const {files,entrypoint="experiment.py",timeout=20,expected} = snapshot;
      const inputs = manifest.inputs = await hashes(files);
      const declared = Object.fromEntries(files.map(f=>[f.name,{bytes:bytes.encode(f.content).length,sha256:inputs[f.name]}]));
      const inspect = async (r,label,prior=false) => {
        const out = await hashes(r.files);
        if (r===first) manifest.outputs=out;
        const valid = Object.hasOwn(inputs,entrypoint) && equal(inputs,r.input_sha256) &&
          (r.entrypoint===undefined || r.entrypoint===entrypoint) && (r.timeout===undefined || r.timeout===timeout) &&
          (prior || !snapshot.runtime || snapshot.runtime===runtime(r)) &&
          (runtime(r)!=="metal" || (entrypoint==="operation.json" && typeof r.device==="string" && r.device &&
            typeof r.precision==="string" && r.precision && ["add","subtract","multiply","matmul"].includes(r.operation))) &&
          (runtime(r)!=="science" || (r.packages && !Array.isArray(r.packages) && typeof r.packages==="object" &&
            Object.keys(r.packages).length>0 && Object.values(r.packages).every(version=>typeof version==="string"))) &&
          (r.file_manifest===undefined || (Array.isArray(r.file_manifest) && r.file_manifest.length===files.length &&
           equal(declared,Object.fromEntries(r.file_manifest.map(({name,bytes,sha256})=>[name,{bytes,sha256}]))))) &&
          r.files.every(f=>out[f.name]===f.sha256) && typeof r.image_id==="string" && !!r.image_id &&
          typeof r.platform==="string" && !!r.platform && typeof r.stdout==="string" && typeof r.stderr==="string" &&
          Number.isInteger(r.exit_code);
        check(label,valid,valid?"Input and artifact SHA-256 digests match the recorded bytes.":"Check the receipt, runtime and file digests.");
        return valid;
      };
      const validFirst = await inspect(first,"Run integrity");
      const validReplay = await inspect(replay,"Replay integrity");
      same = validFirst && validReplay && sameRuntime(first,replay) && sameOutput(first,replay);
      check("Exact replay",same,same?"Runtime, logs, exit status and artifacts match.":"The runs differ or integrity checks failed.");
      const success = first.exit_code===0 && replay.exit_code===0;
      check("Execution",success,success?"Both runs exited successfully.":"A repeated failure is still a failed execution.");
      reproducible = same && success;
      if (expected!=null) {
        const valid = await inspect(expected,"Saved receipt integrity",true);
        crossRuntime = !sameRuntime(first,expected);
        const matches = valid && validFirst && sameOutput(first,expected);
        check("Saved result",matches,matches?"Inputs, logs, exit status and artifacts match the saved result.":"Saved evidence is invalid or the result differs.");
      }
      const artifacts = Object.fromEntries(first.files.map(f=>[f.name,f.content]));
      const ledger = files.find(f=>f.name==="ledger.json");
      if (isBank(files.find(f=>f.name===entrypoint).content,ledger)) {
        const computed = score(JSON.parse(ledger.content));
        check("Paired observations",true,"Five states, two arms and two attempts each. Recorded execution and replay hashes agree.");
        check("Candidate table",artifacts["candidates.csv"]===computed.csv,"Compare every candidate row with the ledger.");
        check("Arm totals",equal(computed.summary,JSON.parse(artifacts["summary.json"])),"Recalculate repairs, clean exits, correct reads and token totals.");
        if (checks.every(c=>c.ok)) {
          bank = computed.summary;
          transitions = computed.transitions;
          science = arms.some(a=>bank[a].within)?"repairs_observed":"no_repairs";
        }
      } else if (checks.every(c=>c.ok)) science="unassessed";
    } catch {
      check("Evidence completeness",false,"A required receipt, digest, paired observation or artifact is missing or invalid.");
    }
    const ok = checks.every(c=>c.ok);
    const verdict = !ok?"disputed":bank?"supported":"inconclusive";
    const finding = !ok?"Verification failed. Inspect "+checks.filter(c=>!c.ok).map(c=>c.label).join(", ")+"."
      :bank?arms.map(a=>a+" repaired "+bank[a].within+"/5 states").join(". ")+"."
      :"Exact replay matched. Scientific validity remains unassessed.";
    const summary = finding+(crossRuntime?" The saved result used a different environment. This was a cross-runtime comparison.":"");
    return {verdict,ok,same,reproducible,crossRuntime,science,summary,checks,hashes:manifest,bank,transitions};
  }

  async function synthesize(v,first,snapshot) {
    if (!v.ok) return v.summary+"\n\nNo scientific conclusion can be drawn from these checks.";
    if (!v.bank) return v.summary+"\n\nBoth runs produced identical logs and "+first.files.length+
      " output files. Review the method and success criteria before using this result.";
    return [v.summary,...arms.map(a=>{
      const b=v.bank[a];
      return "- "+a+" achieved "+b.first+"/5 first-attempt repairs, "+b.revised+"/5 second-attempt repairs, "+
        b.clean_exits+"/10 clean exits and "+b.correct_reads+"/10 correct reads across "+b.generated+" generated tokens.";
    }),"",v.science==="no_repairs"?"Neither arm repaired a saved failure. This does not establish equivalence.":"",
    "These five development cases come from two incidents. There are no held-out cases. Replay checks the ledger and scoring without rerunning the model or independently reviewing the operation labels."].filter(Boolean).join("\n");
  }

  const pick = (obj,keys) => Object.fromEntries(keys.filter(k=>["string","number","boolean"].includes(typeof obj[k])).map(k=>[k,obj[k]]));
  const digestMap = obj => Object.fromEntries(Object.entries(obj || {}).filter(([,v])=>isHash(v)));
  function receipt(r) {
    return {...pick(r,["image_id","image_digest","platform","runtime","entrypoint","timeout","duration_ms","exit_code","stdout","stderr",
        "device","precision","operation","gpu_ms"]),
      ...(r.runtime==="science" && r.packages?{packages:pick(r.packages,Object.keys(r.packages))}:{}),
      files:r.files.map(f=>pick(f,["name","content","sha256"])),input_sha256:digestMap(r.input_sha256),
      ...(r.file_manifest?{file_manifest:r.file_manifest.map(f=>pick(f,["name","bytes","sha256"]))}:{})};
  }
  function handoff(record) {
    const {snapshot,result,replay,verdict:v} = record;
    const output = {...pick(record,["id","name","at","summary"]),result:receipt(result)};
    if (replay) output.replay=receipt(replay);
    if (v) {
      output.match=v.same;
      output.verdict={...pick(v,["verdict","ok","same","reproducible","crossRuntime","science","summary"]),
        checks:v.checks.map(c=>pick(c,["label","ok","detail"])),
        hashes:{inputs:digestMap(v.hashes.inputs),outputs:digestMap(v.hashes.outputs)}};
      if (v.bank) output.verdict.bank=Object.fromEntries(arms.map(a=>[a,pick(v.bank[a],
        ["first","revised","within","clean_exits","correct_reads","generated"])]));
    }
    return {name:record.name,...pick(snapshot,["entrypoint","timeout","runtime"]),
      files:snapshot.files.map(f=>pick(f,["name","content"])),record:output};
  }
  return {verify,synthesize,handoff,sameRuntime};
})();
