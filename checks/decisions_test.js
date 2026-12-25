"use strict";
const assert=require("node:assert/strict");
global.window={};
const decisions=require("../desktop/offline/decisions.js");
assert.equal(decisions,window.Decisions);
const {scope,assess}=decisions;
const user=(text,at)=>({role:"user",text,at});
const prior="Approve K vs K+V only";
const task={title:"Implement K+P, K+V and K+C",description:"Development only. No held-out evaluation.",criteria:["Use the same failure states."]};
const session={messages:[user(prior,"2026-12-21T00:00:01Z"),
  ...Array.from({length:120},()=>({role:"assistant",text:"Approve K vs K+P only"})),
  user("Which arm improved?"),{role:"note",text:"Approve K vs K+C only"}],
  localRuns:[{tasks:[{answer:"Approve K vs K+P only",review:{acknowledged:10}}]}]};
const before=JSON.stringify({session,task});
const priorScope=scope(session);
assert.deepEqual(priorScope,{text:prior,source:"Notebook · M1",at:"2026-12-21T00:00:01Z",arms:["K","K+V"],conflict:false});
assert.equal(assess(priorScope,task).action,"narrow");
assert.deepEqual(assess(priorScope,task).excluded,["K+P","K+C"]);
assert.equal(JSON.stringify({session,task}),before);
assert.deepEqual(scope(JSON.parse(JSON.stringify(session))),priorScope);
assert.equal(scope({}),null);
assert.equal(assess(null,task).action,"none");
assert.equal(assess(priorScope,"K vs K+V only. Do not run K+P or K+C.").action,"none");
assert.equal(assess(priorScope,"Run K+P").action,"human");
assert.equal(assess(priorScope,"No held-out evaluation, implement K+P, K+V and K+C").action,"narrow");
assert.equal(assess(priorScope,"Never run K+P or K+C, instead run K+V").action,"none");
assert.equal(assess(priorScope,"Do not run K+V, run K+P").action,"human");
assert.equal(assess(priorScope,"Simulate UK+V and UK+C").action,"none");
assert.equal(assess(priorScope,"Review literature").action,"none");
assert.equal(assess(priorScope,{answer:"Implement K+V alongside K+P"}).action,"narrow");
assert.equal(assess(priorScope,{criteria:["Compare K + C vs. K + V"]}).action,"narrow");
for (const text of ["Do not approve K vs K+V only","Should I approve K vs K+V only?",
  "He said: Approve K vs K+V only","K vs K+V only?","Use answer as input",
  "Approve K vs K+V only if all tests pass","Quoted message\nApprove K vs K+V only",
  "Approve K vs K+V only; spend $99","Black and white only.","Approve not vs K+P only"]) {
  assert.equal(scope({messages:[user(text)]}),null,text);
}
for (const metadata of [{role:"assistant"},{provider:"codex"},{imported:true},{synthetic:true},{recap:true},{source:"Imported transcript"}])
  assert.equal(scope({messages:[{...user(prior),...metadata}]}),null);
assert.equal(scope({decisions:[{source:"Agent summary",text:prior}]}),null);
const competing=[user(prior,1),user("Approve K vs K+C only",2)];
assert.equal(scope({messages:competing}).conflict,true);
assert.equal(assess(scope({messages:competing}),task).action,"human");
assert.equal(scope({messages:[user(prior),user("Revoke approval for K vs K+V")]}).conflict,true);
assert.equal(scope({messages:[user(prior),user("Never run K+V"),user(prior)]}).conflict,true);
const replace={source:"Scope editor",text:"Replace previous scope with K vs K+P only",at:3};
assert.equal(scope({messages:competing,decisions:[replace]}).conflict,false);
assert.equal(scope({messages:competing,decisions:[{...replace,at:1}]}).conflict,true);
assert.equal(scope({messages:competing,decisions:[{...replace,at:2}]}).conflict,true);
const other=scope({messages:[user("I approve only Control versus Treatment.")]});
assert.deepEqual(other.arms,["Control","Treatment"]);
assert.deepEqual(assess(other,"Compare Control vs Treatment vs Placebo").excluded,["Placebo"]);
console.log("Notebook decision recall, origin filtering, conflicting scopes, explicit replacement and bounded comparison routing passed.");
assert.equal(assess(priorScope,{answer:"| Gains vs K | Regressions vs K |\nHistorical K+P and K+C were deferred."}).action,"none");
assert.equal(assess(priorScope,"Gains vs K · Regressions vs K").action,"none");
assert.deepEqual(assess(priorScope,{answer:"Next step: Implement K+P, K+V and K+C"}).excluded,["K+P","K+C"]);
