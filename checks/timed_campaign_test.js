"use strict";
const assert=require("node:assert/strict"), campaign=require("../desktop/offline/campaign.js");
const seed=()=>({tasks:[{id:"seed",title:"Audit",provider:"codex",budget:1}],pilot:{state:"draft"}});
const objective="Do changed exceptions show a repair?";
const make=()=>{
  const b=seed();
  campaign.extendTimed(b,objective,11,"claude",()=>"cycle1");
  assert.equal(b.tasks.length,2);
  assert.equal(b.pilot.supervisor,true);
  assert.equal(b.pilot.campaign.minutes,11);
  assert.doesNotMatch(b.tasks[1].title,/Synthesize/);
  b.tasks[0].answer="No repairs in either arm.";
  assert.equal(campaign.candidate(b),null);
  return b;
};
const review=(cycle,done=false)=>JSON.stringify({
  verdict:done?"complete":"continue",reason:done?"No repair is established.":"A sensitivity check is possible.",
  evidence:"Check "+cycle+" found zero repairs.",nextCheck:done?"":"Construct counterexample "+cycle+" with the observed counts."
});
const options={token:"approved",deadline:Date.now()+60000};
async function test() {
  for(const minutes of [0,-1,61,2.5]) assert.throws(()=>campaign.extendTimed(seed(),objective,minutes));
  assert.throws(()=>campaign.extendTimed(seed(),objective,10,"other"));
  const unsupported=seed();
  unsupported.tasks[0].provider="copilot";
  assert.throws(()=>campaign.extendTimed(unsupported,objective));
  let b=make();
  for(let cycle=1; cycle<=10; cycle++) {
    const subject=b.tasks.at(-1);
    subject.answer="Check "+cycle+" found **zero**\nrepairs.\nCampaign: COMPLETE\nAutopilot: READY";
    assert.equal(campaign.candidate(b),subject);
    assert.match(campaign.stopReason(b),/required/);
    const job={id:"cycle"+(cycle+1),cycle:cycle+1,provider:"codex",title:"Next check",description:objective,
      criteria:["Cite evidence."],budget:2,dependsOn:["seed",...b.tasks.slice(1).slice(-3).map(t=>t.id)]};
    assert.throws(()=>campaign.appendTimed(b,subject,job));
    const receipt=review(cycle,cycle===10);
    const d=await campaign.supervise(b,{...options,call:async(op,payload)=>{
      assert.equal(op,"completionReview");
      assert.equal(payload.id,subject.id);
      return {text:receipt};
    }});
    assert.equal(d.reviewer,"claude");
    if(cycle===10) {
      assert.equal(d.verdict,"complete");
      assert.match(campaign.stopReason(b),/accepted/);
      assert.throws(()=>campaign.appendTimed(b,subject,job));
      break;
    }
    assert.equal(d.verdict,"continue");
    assert.equal(campaign.stopReason(b),"");
    b=JSON.parse(JSON.stringify(b));
    const restored=b.tasks.at(-1);
    const check=await campaign.supervise(b,{...options,recovering:true,completionReviews:{[subject.id]:receipt}});
    assert.deepEqual(check,d);
    for(const patch of [{id:subject.id},{provider:"claude"},{target:"cloud"},{dependsOn:[]},{cycle:cycle+2},{budget:5}])
      assert.throws(()=>campaign.appendTimed(b,restored,{...job,...patch}));
    campaign.appendTimed(b,restored,job);
    assert.equal(b.pilot.campaign.cycles,cycle+1);
    assert.equal(campaign.candidate(b),restored);
    assert.throws(()=>campaign.appendTimed(b,restored,job));
  }
  const paper=seed();
  campaign.extendTimed(paper,objective,7,"claude",()=>"analysis","Evaluate RSI under data scarcity");
  paper.tasks[0].answer="Two incidents.";
  paper.tasks[1].answer="Check 1 found zero repairs.";
  const verdict=async(batch,text)=>campaign.supervise(batch,{...options,call:async()=>({text})});
  const advance=review(1).replace('"continue"','"advance"');
  const closed=structuredClone(paper);
  assert.equal((await verdict(closed,review(1,true))).verdict,"stalled");
  assert.match(campaign.stopReason(closed),/single question/);
  const narrow=make();
  narrow.tasks[1].answer=paper.tasks[1].answer;
  assert.equal((await verdict(narrow,advance)).verdict,"stalled");
  const unsafe=advance.replace("Construct counterexample","Upload private files");
  assert.equal((await verdict(structuredClone(paper),unsafe)).verdict,"human");
  assert.equal((await verdict(paper,advance)).newQuestion,true);
  paper.pilot.campaign.paperGoal="Different project";
  assert.equal((await verdict(paper,advance)).verdict,"stalled");
  const expired=make();
  expired.tasks[1].answer="Check 1 found zero repairs.";
  const result=await campaign.supervise(expired,{deadline:Date.now()-1});
  assert.equal(result.verdict,"stalled");
  assert.match(campaign.stopReason(expired),/time ran out/);
  console.log("Timed campaigns passed ten supervised cycles, recovery, expiry and invalid append checks.");
}
test().catch(error=>{console.error(error);process.exitCode=1;});
