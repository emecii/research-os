"use strict";

// Explicit opt-in only. From repo root on macOS, with Python >=3.11:
// BENCH_LIVE_COUNCIL=1 node checks/council_live.js
// Three fresh read-only Codex sessions use your existing account.
const assert=require("node:assert/strict");
const {execFileSync}=require("node:child_process");
const fs=require("node:fs"),os=require("node:os"),path=require("node:path");
const {review}=require("../desktop/offline/autopilot.js");
const rows=require("../bench/study03/results.json").filter(r=>r.problem==="Weekly");
async function main() {
  assert.equal(process.env.BENCH_LIVE_COUNCIL,"1","Live council uses three Codex turns. Set BENCH_LIVE_COUNCIL=1 to opt in.");
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),"research-council-"));
  try {
    const program=path.join(dir,"council");
    execFileSync("swiftc",["desktop/ApprovedPlan.swift","desktop/Council.swift","checks/council_prompt.swift","-o",program]);
    const metrics=arm=>{
      const r=rows.find(r=>r.arm===arm);
      return arm+": sMAPE "+r.smape.toFixed(4)+"%, MASE "+r.mase.toFixed(4);
    };
    const answer=[metrics("Research OS"),metrics("Codex"),
      "Research OS has lower sMAPE and slightly higher MASE. This one panel shows a trade-off, not an overall winner.",
      "Autopilot: REVIEW"].join("\n");
    const prompts=JSON.parse(execFileSync(program,{input:answer}));
    const sessions=new Set();
    const start=Date.now(), deadline=start+300000;
    const decision=await review({task:{id:"case",answer},token:"fixture",deadline,council:true,
      call:async(action,{id,role})=>{
        assert.equal(action,"planExpert");
        assert.equal(id,"case");
        const cwd=fs.mkdtempSync(path.join(dir,"workspace-"));
        const input=JSON.stringify({provider:"codex",cwd,prompt:prompts[role]});
        const result=JSON.parse(execFileSync(process.env.PYTHON||"python3",["desktop/native_turn.py"],
          {input,timeout:Math.min(120000,deadline-Date.now())}));
        sessions.add(result.sessionId);
        return result;
      }});
    console.log(JSON.stringify({source:"Study 03 Weekly",provider:"codex",answer,
      seconds:(Date.now()-start)/1000,distinctSessions:sessions.size,decision},null,2));
    assert.equal(sessions.size,3);
    assert.equal(decision.reviews.length,3);
  } finally { fs.rmSync(dir,{recursive:true,force:true}); }
}
main().catch(()=>{console.error("Council smoke failed. Check opt-in, Python, Swift and Codex sign-in.");process.exitCode=1;});
