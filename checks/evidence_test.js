"use strict";
// node checks/evidence_test.js [saved-Bank-experiment.json]
const assert = require("node:assert/strict");
const {createHash,webcrypto} = require("node:crypto");
global.window = {};
global.crypto ||= webcrypto;
require("../desktop/offline/evidence.js");
const {verify,synthesize,handoff} = window.ResearchEvidence;
const sha = text => createHash("sha256").update(text).digest("hex");
const file = (name,content) => ({name,content,sha256:sha(content)});
const script = {name:"experiment.py",content:"print('✓')",privateNote:"secret"};
const snapshot = {entrypoint:script.name,timeout:20,runtime:"monty",files:[script],context:"secret"};
function receipt(s,files) {
  return {runtime:"monty",image_id:"monty:1.7.0",image_digest:"monty:1.7.0",platform:"monty/arm64",
    stdout:"✓",stderr:"",exit_code:0,duration_ms:100,files,privateNote:"secret",
    input_sha256:Object.fromEntries(s.files.map(f=>[f.name,sha(f.content)]))};
}
function paired(positive=false) {
  const records=[],lines=["row,step,arm,attempt,exit_ok,correct_read,repaired,outcome,error,generated,candidate_sha256"];
  const totals={first:0,revised:0,within:0,clean_exits:0,correct_reads:0,generated:10};
  for (const [row,step] of [[6,2],[6,3],[101,1],[101,2],[101,3]]) {
    for (const arm of ["K","K+V"]) for (const attempt of [1,2]) {
      const success=positive && arm==="K" && row===6 && step===2;
      const hash=sha([row,step,arm,attempt].join());
      records.push({row,step,arm,attempt,success,matched:true,prefix_ok:true,generated:1,error:success?"":"E: bad",
        reads:success?["dataset/Bank/telemetry/2021_03_06/metric/metric_container.csv"]:[],
        review:success?"verified operation":"",candidate_sha256:hash,record_sha256:hash,execution_sha256:hash,
        replay_sha256:hash,prompt_sha256:sha([row,step].join())});
      lines.push([row,step,arm,attempt,success?"True,True,True,verified operation,":"False,False,False,execution error,E",1,hash].join());
    }
  }
  const summary={"K":positive?{...totals,first:1,revised:1,within:1,clean_exits:2,correct_reads:2}:totals,"K+V":totals};
  const s={...snapshot,files:[script,{name:"ledger.json",content:JSON.stringify(records)}]};
  const r=receipt(s,[file("summary.json",JSON.stringify(summary)),file("candidates.csv",lines.join("\r\n")+"\r\n")]);
  return {s,r,records};
}
async function main() {
  const first=receipt(snapshot,[file("µ.txt","✓")]);
  const replay={...first,duration_ms:200};
  const science={...first,runtime:"science",image_id:"sha256:123",packages:{numpy:"1.0"}};
  const scientificSnapshot={...snapshot,runtime:"science"};
  assert.equal((await verify(science,science,scientificSnapshot)).ok,true);
  assert.equal((await verify(science,{...science,packages:{numpy:"2.0"}},scientificSnapshot)).ok,false);
  assert.deepEqual(handoff({snapshot:scientificSnapshot,result:science}).record.result.packages,science.packages);
  const metalSnapshot={runtime:"metal",entrypoint:"operation.json",files:[{name:"operation.json",content:'{"operation":"add","a":[1],"b":[1]}'}]};
  const metal={...receipt(metalSnapshot,[file("result.json",'{"output":[2]}')]),runtime:"metal",image_id:"metal:1:123",
      precision:"float32",device:"Test GPU",gpu_ms:0.3,operation:"add"};
  assert.equal((await verify(metal,{...metal,gpu_ms:10},metalSnapshot)).ok,true);
  for(const diff of [{device:"Other GPU"},{precision:"float16"},{operation:"matmul"}]) {
    assert.equal((await verify(metal,{...metal,...diff},metalSnapshot)).ok,false);
  }
  const shared=handoff({snapshot:metalSnapshot,result:metal}).record.result;
  assert.equal(shared.device,metal.device);
  assert.equal(shared.gpu_ms,metal.gpu_ms);
  const generic=await verify(first,replay,{...snapshot,expected:structuredClone(first)});
  assert.equal(generic.ok,true);
  assert.equal(generic.verdict,"inconclusive");
  assert.equal(generic.reproducible,true);
  const expected={...first,runtime:"docker",image_id:"docker-image",image_digest:"docker-digest",platform:"linux/arm64"};
  const cross=await verify(first,replay,{...snapshot,expected});
  assert.ok(cross.ok && cross.crossRuntime);
  assert.match(await synthesize(cross,first,snapshot),/cross-runtime/);
  assert.equal((await verify(first,replay,{...snapshot,expected:{...expected,input_sha256:{}}})).ok,false);
  const other={...snapshot,files:[script,{name:"ledger.json",content:"[]"}]};
  const otherResult=receipt(other,[file("candidates.csv","other data")]);
  assert.equal((await verify(otherResult,otherResult,other)).science,"unassessed");
  for (const change of [{stdout:"different"},{stderr:"different"},{platform:"other"},{image_id:"other"},
    {files:[{...first.files[0],content:"forged"}]},{files:[...first.files,...first.files]},
    {file_manifest:[]},{input_sha256:{}},{files:[file("µ.txt","different")]}]) {
    assert.equal((await verify(first,{...replay,...change},snapshot)).ok,false);
  }
  const failed={...first,exit_code:1};
  assert.equal((await verify(failed,failed,snapshot)).reproducible,false);
  assert.equal((await verify(first,replay,{...snapshot,expected:{...first,stdout:"changed"}})).ok,false);
  assert.equal((await verify(first,null,snapshot)).ok,false);
  for (const positive of [true,false]) {
    const {s,r,records}=paired(positive);
    const v=await verify(r,structuredClone(r),s);
    assert.equal(v.verdict,"supported");
    assert.equal(v.science,positive?"repairs_observed":"no_repairs");
    assert.equal(v.bank.K.within,Number(positive));
    assert.equal(v.transitions.K.changed,5);
    assert.equal(v.transitions.K.clean,Number(positive));
    const summary=await synthesize(v,r,s);
    assert.match(summary,/held-out/);
    const pkg=handoff({name:"Test",snapshot:s,result:r,replay:r,summary,verdict:v,messages:["secret"],steps:[{context:"secret"}]});
    assert.ok(!JSON.stringify(pkg).includes("secret"));
    assert.deepEqual(pkg.record.verdict.hashes,v.hashes);
    assert.equal((await verify(pkg.record.result,pkg.record.replay,pkg)).ok,true);
    for (const i of [0,1]) {
      const forged=structuredClone(r),f=forged.files[i];
      forged.files[i]=file(f.name,f.content.replace(i?"6,2":"generated","INVALID"));
      assert.equal((await verify(forged,structuredClone(forged),s)).ok,false);
    }
    records[0].prompt_sha256=sha("different");
    s.files[1].content=JSON.stringify(records);
    const changed=receipt(s,r.files);
    assert.equal((await verify(changed,structuredClone(changed),s)).ok,false);
  }
  if (process.argv[2]) {
    const pkg=JSON.parse(require("node:fs").readFileSync(process.argv[2],"utf8"));
    const r=pkg.record.result;
    const v=await verify(r,structuredClone(r),{...pkg,expected:r});
    assert.equal(v.science,"no_repairs");
    assert.deepEqual(v.transitions,{"K":{changed:0,changedError:0,clean:0,correctReads:0},"K+V":{changed:4,changedError:2,clean:0,correctReads:0}});
    assert.deepEqual([v.bank.K.generated,v.bank["K+V"].generated],[2960,2948]);
  }
  console.log("Offline evidence checks passed.");
}
main().catch(e=>{console.error(e);process.exitCode=1;});
