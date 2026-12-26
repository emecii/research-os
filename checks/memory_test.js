"use strict";
// Optional argument is a private Studio evidence export. Nothing leaves disk.
const assert=require("node:assert/strict");
global.window={};
global.crypto ||= require("node:crypto").webcrypto;
require("../desktop/offline/decisions.js");
require("../desktop/offline/evidence.js");
require("../desktop/offline/memory.js");
const task=(answer,props={})=>({answer,title:"Check evidence",provider:"codex",description:"Compare K vs K+V.",...props});
const batch=t=>({context:"PRIVATE old context",tasks:[t]});
async function main(){
  const s={messages:[{role:"note",text:"PRIVATE"},{role:"user",text:"Approve K vs K+V only"}],
    localRuns:[task("Later observation contradicts gain."),task("PRIVATE",{provider:"claude"}),
      task("PRIVATE",{review:{action:"human",held:1}}),task("PRIVATE",{description:"Implement K+P"}),
      task("PRIVATE /Users/me/source.py"),task("PRIVATE api_key=example"),task("Provisional result",{review:{action:"human",acknowledged:1}}),
      ...Array.from({length:10},()=>task("A".repeat(8000))),task("Initial gain.",{description:"No held-out evaluation."})].map(batch)};
  const m=await window.ProjectMemory.build(JSON.parse(JSON.stringify(s)),"codex");
  assert.equal(m.included,6);
  assert.ok(m.text.length<9000);
  for(const p of ["Initial gain.","Later observation","Development only","Provisional result","K vs K+V only"]) assert.ok(m.text.includes(p));
  assert.doesNotMatch(m.text,/PRIVATE/);
  assert.doesNotMatch((await window.ProjectMemory.build(s,"claude")).text,/Initial gain/);
  if(process.argv[2]){
    const pkg=JSON.parse(require("node:fs").readFileSync(process.argv[2],"utf8"));
    const r=pkg.record.result;
    s.experiments=[{snapshot:pkg,result:r,replay:pkg.record.replay||structuredClone(r),summary:"PRIVATE"}];
    const w={integrity:{valid:true},sources:[{sha256:r.input_sha256[pkg.entrypoint]}]};
    s.localRuns.push(batch(task("PRIVATE",{workspace:w})));
    const verified=await window.ProjectMemory.build(s,"codex");
    assert.match(verified.text,/K repaired 0\/5 states. K\+V repaired 0\/5 states/);
    assert.doesNotMatch(verified.text,/PRIVATE|telemetry|ledger.json/);
    s.experiments[0].replay.stdout+="altered";
    const fail=await window.ProjectMemory.build(s,"codex");
    assert.match(fail.text,/Verification failed/);
    assert.doesNotMatch(fail.text,/K repaired/);
    w.integrity.valid=false;
    assert.equal((await window.ProjectMemory.build(s,"codex")).receipts,0);
    console.log("Bank saved scoring, tampered replay, and disconnected workspace checked.");
  }
  console.log("Project memory, bounded history, decisions, provider and privacy checks passed.");
}
main().catch(e=>{console.error(e);process.exitCode=1});
