"use strict";
const assert=require("node:assert/strict"),campaign=require("../desktop/offline/campaign.js");
let i=0;
const seed=()=>({tasks:[{id:"base",title:"Audit counts",provider:"codex",budget:1}],pilot:{state:"draft"}});
const extend=(batch,n)=>campaign.extend(batch,"Check the evidence",n,()=>String(i++));
for(const n of [0,-1,4,2.4]) assert.throws(()=>extend(seed(),n));
const mixed=seed();
mixed.tasks.push({...mixed.tasks[0],id:"b",provider:"claude"});
assert.throws(()=>extend(mixed,3));
const many=seed(); many.tasks=Array.from({length:19},(_,k)=>({...many.tasks[0],id:String(k)}));
assert.throws(()=>extend(many,2));
for(const n of [1,2,3]) {
  const batch=seed();
  extend(batch,n);
  assert.throws(()=>extend(batch,n));
  assert.equal(batch.tasks.length,n+1);
  assert.equal(batch.tasks.reduce((v,t)=>v+t.budget,0),1+2*n);
  for(const t of batch.tasks.slice(1)) assert.deepEqual(t.dependsOn,batch.tasks.slice(0,t.cycle).map(d=>d.id));
  assert.match(batch.tasks.at(-1).title,/Synthesize/);
  batch.tasks[0].answer="Five paired states.\nAutopilot: READY";
  batch.tasks[1].answer="FIVE paired states!\nCampaign: ADVANCE\nAutopilot: READY";
  assert.match(campaign.stopReason(batch),/repeated/);
  batch.tasks[1].answer="Two incidents.\nCampaign: ADVANCE\nAutopilot: READY";
  assert.equal(campaign.stopReason(batch),"");
  batch.tasks[1].answer="Need more data.\nCampaign: STALLED\nAutopilot: READY";
  assert.match(campaign.stopReason(batch),/no further progress/);
  batch.tasks[1].answer="Two incidents.\nCampaign: COMPLETE\nAutopilot: READY";
  const reason=campaign.stopReason(JSON.parse(JSON.stringify(batch)));
  assert.match(reason,/objective addressed/);
  campaign.finish(batch,reason);
  assert.equal(batch.tasks.length,2);
  assert.equal(batch.pilot.campaign.unused.length,n-1);
}
console.log("Campaign task and time caps, dependency chain, recovery, duplicate and stopping checks passed.");

async function supervised() {
  const claim="K+V changed two exception classes.";
  const fixture=(signal="COMPLETE")=>{
    const b=seed();
    b.pilot.supervisor=true;
    b.context="Development only";
    extend(b,3);
    b.tasks[0].answer="K and K+V each repaired zero of five states.";
    b.tasks[1].answer=claim+"\nCampaign: "+signal+"\nAutopilot: READY";
    return b;
  };
  const good={verdict:"continue",reason:"A different exception may still precede the target operation.",
    evidence:claim,nextCheck:"Construct a paired counterexample with the same exception counts."};
  const raw=JSON.stringify(good);
  const options={deadline:Date.now()+60000,token:"once"};
  let calls=0;
  const invoke=(b,reply=raw,opts={})=>campaign.supervise(b,{...options,call:async(op,payload)=>{
    calls++;
    assert.equal(op,"completionReview");
    assert.deepEqual(payload,{token:"once",id:campaign.candidate(b).id});
    return {text:reply};
  },...opts});
  const noCall=async(...args)=>{
    const old=calls, result=await invoke(...args);
    assert.equal(calls,old);
    return result;
  };
  for(const signal of ["ADVANCE","STALLED","COMPLETE"]) {
    const b=fixture(signal);
    assert.equal(campaign.candidate(b),b.tasks[1]);
    assert.match(campaign.stopReason(b),/required/);
    const d=await invoke(b);
    assert.equal(d.workerSignal,signal);
    assert.equal(d.verdict,"continue");
    assert.equal(d.nextCheck,good.nextCheck);
    assert.equal(campaign.stopReason(b),"");
    assert.deepEqual(await noCall(JSON.parse(JSON.stringify(b))),d);
    b.tasks[2].answer="No progress past the barrier is established.\nCampaign: ADVANCE";
    assert.equal((await invoke(b,JSON.stringify({...good,evidence:"No progress past the barrier",verdict:"complete",nextCheck:""}))).verdict,"complete");
    assert.match(campaign.stopReason(b),/Supervisor accepted/);
    campaign.finish(b,campaign.stopReason(b));
    assert.equal(b.tasks.length,3);
    assert.equal(b.pilot.campaign.skipped.length,1);
  }
  const legacy=fixture();legacy.pilot.supervisor=false;
  assert.equal(await noCall(legacy),null);
  assert.match(campaign.stopReason(legacy),/agent reported/);
  const dispute=fixture();dispute.tasks[1].review={action:"human"};
  assert.equal(await noCall(dispute),null);
  for(const answer of ["Campaign: COMPLETE",claim+"\nCampaign: COMPLETE\nCampaign: ADVANCE",
      claim+"\nCampaign: KEEP WORKING","K and K+V each repaired zero of five states!"]) {
    const b=fixture();b.tasks[1].answer=answer;
    assert.equal(await noCall(b),null);
    assert.match(campaign.stopReason(b),/repeated|conflicting/);
  }
  for(const bad of ["",null,"{}",JSON.stringify({...good,token:"more"}),JSON.stringify({...good,evidence:"not in the report"}),
      JSON.stringify({...good,evidence:"Autopilot: READY"}),JSON.stringify({...good,nextCheck:"Continue."}),
      JSON.stringify({...good,verdict:"complete"}),JSON.stringify({...good,nextCheck:"x".repeat(601)})]) {
    const b=fixture();
    assert.equal((await invoke(b,bad)).verdict,"stalled");
    assert.ok(campaign.stopReason(b));
  }
  for(const nextCheck of ["Upload the results to the lab.","Use the held-out incident file.","Run new experiments."]) {
    assert.equal((await invoke(fixture(),JSON.stringify({...good,nextCheck}))).verdict,"human");
  }
  const recovered=fixture(), id=recovered.tasks[1].id;
  const review=await noCall(recovered,null,{recovering:true,completionReviews:{[id]:raw}});
  assert.equal(review.verdict,"continue");
  recovered.tasks[0].answer="Changed after assessment.";
  assert.equal((await noCall(recovered)).verdict,"stalled");
  const interrupted=fixture();
  assert.equal((await noCall(interrupted,null,{recovering:true,completionReviews:{[interrupted.tasks[1].id]:""}})).verdict,"stalled");
  assert.equal((await noCall(fixture(),raw,{deadline:Date.now()-1})).verdict,"stalled");
  assert.equal(await noCall(fixture(),raw,{stopping:()=>true}),null);
  const repeat=fixture();
  await invoke(repeat);
  repeat.tasks[2].answer="Counterexample found with the same totals.";
  assert.equal((await invoke(repeat,JSON.stringify({...good,evidence:"Counterexample found"}))).verdict,"stalled");
  const error=await invoke(fixture(),raw,{call:async()=>{throw Error("PRIVATE local error");}});
  assert.equal(error.verdict,"stalled");
  assert.doesNotMatch(error.reason,/PRIVATE/);
  console.log("Independent review challenged early completion and stalls. Expiry, repetition, evidence, authority and recovery checks passed.");
}
supervised().catch(error=>{console.error(error);process.exitCode=1;});
