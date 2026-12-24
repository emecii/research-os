"use strict";
// Run with node checks/planner_test.js. Evaluate the actual WebView script.
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const ctx=vm.createContext({});
vm.runInContext(fs.readFileSync(path.join(__dirname,"../desktop/offline/planner.js"),"utf8"),ctx);
const {studioPlanningPrompt:prompt,studioParsePlan:parse}=ctx;
const tasks=["Build evaluator","Build replay","Implement variants","Run development tests","Freeze protocol"]
  .map((title,i)=>({number:i+1,title,description:"Collect documented evidence for "+title,
    criteria:"Record measured results or identify missing data.",dependsOn:[[],[],[2],[1,2,3],[4]][i],
    reason:["No prerequisite","No prerequisite","Uses replay","Needs evaluator, replay and variants","Uses development results"][i]}));
const drafts=tasks.map((t,i)=>({title:t.title,id:"private-id-"+t.number,description:t.title,
  criteria:[t.criteria],dependsOn:(i===4?[]:t.dependsOn).map(n=>"private-id-"+n),
  unresolved:i===4?"Development results":undefined,context:"private checkpoint",target:"agent",budget:30}));
const before=JSON.stringify(drafts);
const packet=prompt("unselected notebook text",drafts);
for (const secret of ["private-id","private checkpoint","unselected notebook text","budget","target"])
  assert(!packet.includes(secret),secret);
assert(packet.includes("Development results"));
const raw=JSON.stringify({tasks});
const plan=JSON.parse(JSON.stringify(parse(raw,drafts)));
assert.deepEqual(plan.map(t=>t.dependsOn),[[],[],[1],[0,1,2],[3]]);
assert.deepEqual(plan.map(t=>t.id),drafts.map(d=>d.id));
assert.equal(plan[4].reason,"Uses development results");
assert.equal(JSON.stringify(drafts),before);
assert(prompt("Review the experiment results.",[]).includes("Review the experiment results."));
assert(!("id" in parse(raw,[])[0]));
assert.throws(()=>prompt("",[]));
assert.throws(()=>prompt("x".repeat(128000),[]));
assert.throws(()=>prompt("",drafts.slice(1)),/prerequisite/);
assert.throws(()=>prompt("",[drafts[0],drafts[0]]));
assert.throws(()=>prompt("",[{...drafts[0],dependsOn:[drafts[0].id]}]),/circular/);
assert.throws(()=>parse(raw,drafts.map((d,i)=>({...d,locked:i===4}))),/required dependency/);
for (const change of [
  {number:"5"},{title:"Changed"},{criteria:" "},{reason:null},{description:"x".repeat(16001)},
  {dependsOn:[5]},{dependsOn:[6]},{dependsOn:[0]},{dependsOn:[1,1]},{dependsOn:["4"]},{dependsOn:[1.5]},
  {dependsOn:null},{destination:"agent"},{budget:300},{assignee:123},{provider:"claude"},{id:"other"}
]) {
  const changed=tasks.slice();
  changed[4]={...changed[4],...change};
  assert.throws(()=>parse(JSON.stringify({tasks:changed}),drafts),JSON.stringify(change));
}
for (const response of ["null","oops","[]",raw+" extra",JSON.stringify({tasks,execute:true}),
  '{"tasks":[]}',JSON.stringify({tasks:tasks.slice(0,4)}),JSON.stringify({tasks:tasks.slice().reverse()})])
  assert.throws(()=>parse(response,drafts));
const cycle=tasks.map((t,i)=>i===0?{...t,dependsOn:[5]}:t);
assert.throws(()=>parse(JSON.stringify({tasks:cycle}),drafts),/circular/);
const removed=tasks.map((t,i)=>i===3?{...t,dependsOn:[1,2]}:t);
assert.throws(()=>parse(JSON.stringify({tasks:removed}),drafts),/required dependency/);
assert.equal(JSON.stringify(drafts),before);
console.log("Planner privacy, five-task inference, locked choices, graph integrity and malformed response checks passed.");
