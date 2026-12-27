"use strict";
const assert=require("node:assert/strict");
const policy=require("../desktop/offline/autopilot.js");
const {record,rollback,ledger,describe}=require("../desktop/offline/briefs.js");

async function exercise() {
  const task={id:"1",title:"Analyze the development results",criteria:["Show denominators."],
    description:"K: 0/5\nK+V: 0/5",answer:"K: 0/5 = 0%\nK+V: 0/5 = 0%\nAutopilot: REVIEW"};
  const suggestion=policy.route({...task,answer:"Minimum next check: Compare paired repair rates for K and K+V on held-out incidents."},false,"Development only.");
  assert.equal(suggestion.action,"continue");
  assert.match(suggestion.reason,/outside this development plan/);
  const batch={pilot:{},context:"PRIVATE CONTEXT",tasks:[task]};
  const check=()=>policy.review({task,council:false,deadline:Date.now()+60000,call:()=>assert.fail("Unexpected review")});
  task.review=await check();
  assert.equal(task.review.action,"continue");
  record(batch,task,task.review);
  assert.equal(ledger(batch)[0].actor,"Local verifier");
  task.answer=task.answer.replace("0/5 = 0%","0/5 = 40%");
  assert.equal((await check()).action,"human");
  for (const request of ["Can we publish the results?","May we use held-out data?","Should we use a paid GPU?",
    "No approval needed for analysis. Please approve additional GPU hours.","I need your approval to expand the budget."]) {
    task.answer=request+"\nAutopilot: READY";
    task.review=await check();
    assert.equal(task.review.action,"human",request);
    assert.ok(describe(task).boundary);
  }
  assert.match(describe(task).question,/additional resources/);
  assert.equal(describe(task).criteria,"Show denominators.");
  assert.equal(policy.classify("Neither arm repaired the cases. No additional approval is required.").action,"continue");
  assert.equal(policy.classify("We do not need approval for the current analysis.").action,"continue");
  assert.equal(policy.classify("No new funding is required. May I upload the data?").action,"human");
  record(batch,task,task.review);
  const row=record(batch,task,task.review,{action:"hold",at:Date.now(),reason:"Kept limits."});
  assert.equal(ledger(batch).at(-1).actor,"You");
  rollback(batch,row);
  const reopened=JSON.parse(JSON.stringify(batch));
  assert.deepEqual(ledger(reopened).map(e=>e.actor),["Local verifier","Studio"]);
  assert.doesNotMatch(JSON.stringify(ledger(reopened)),/PRIVATE CONTEXT|I need your approval/);
  assert.deepEqual(ledger({}),[]);
  assert.equal(record({},task,task.review),undefined);
  console.log("M50–51 passed. Local arithmetic, actual requests, hold rollback, provenance and privacy.");
}
exercise().catch(err=>{console.error(err);process.exitCode=1;});
