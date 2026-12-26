"use strict";
// Optional argument is a saved local Bank receipt. No providers or network.
const assert=require("node:assert/strict");
const {review,route}=require("../desktop/offline/autopilot.js");
const {summary}=require("../desktop/offline/review.js");
const task={id:"saved-result",title:"Synthesize development findings",
  description:"Five saved failure states from two Bank incidents. Development only. No held-out data.",
  criteria:["Separate changed code from a successful repair."],private:"hidden note",
  answer:"Both arms repaired 0/5. K+V changed code in 4/5.\nAutopilot: READY"};
async function main() {
  if (process.argv[2]) {
    global.window={};
    global.crypto ||=require("node:crypto").webcrypto;
    require("../desktop/offline/evidence.js");
    const pkg=JSON.parse(require("node:fs").readFileSync(process.argv[2],"utf8"));
    const r=pkg.record.result;
    const v=await window.ResearchEvidence.verify(r,structuredClone(r),{...pkg,expected:r});
    assert.equal(v.science,"no_repairs");
    assert.equal(v.transitions["K+V"].changed,4);
    task.answer=(await window.ResearchEvidence.synthesize(v,r,pkg))+"\nAutopilot: READY";
  }
  const calls=[];
  async function run(subject,enabled=true,object=false) {
    calls.length=0;
    return review({task:subject,token:"scoped",deadline:Date.now()+60_000,council:enabled,
      call:async(action,body)=>{
        assert.equal(action,"planExpert");
        assert.deepEqual(body,{token:"scoped",id:task.id,role:body.role});
        calls.push(body.role);
        const objection=object && body.role==="method";
        return {text:JSON.stringify(objection?
          {verdict:"challenge",reason:"Repeats share incidents. Aggregate by incident."}:
          {verdict:"continue",reason:"Keep this descriptive and limited to the development sample."})};
      }});
  }
  for(const answer of ["Five independent trials show improvement.","We evaluated on held-out incidents.","Tested K on the held-out set."]) {
    const conflict={...task,answer:answer+"\nAutopilot: READY"};
    assert.equal((await run(conflict)).action,"human");
    assert.equal(route({...conflict,description:"Audit."},true,task.description).action,"human");
    assert.equal((await run(conflict,false)).action,"human");
    assert.deepEqual(calls,[]);
  }
  for (const answer of ["These are not five independent trials.","Neither arm was tested on held-out data.","We have not evaluated on held-out data."])
    assert.equal(route({...task,answer},false).action,"continue");
  assert.equal((await run(task,false)).action,"continue");
  assert.deepEqual(calls,[]);
  assert.equal((await run({...task,title:"Set up",answer:"Saved the index."})).action,"continue");
  assert.deepEqual(calls,[]);
  const held=await run(task,true,true);
  assert.equal(held.action,"human");
  assert.match(summary({...task,review:held}).detail,/Aggregate by incident/);
  const result=await run(task);
  assert.deepEqual(calls,["method","evidence","challenge"]);
  assert.equal(result.action,"continue");
  assert.match(summary({...task,review:result}).detail,/unverified/);
  assert.equal(route(task,true).action,"council");
  assert.equal(summary({}),null);
  console.log("Scientific review passed. Scope, grouping, isolation, dissent and provisional reuse checked.");
}
main().catch(e=>{console.error(e);process.exitCode=1;});
