"use strict";
// No credentials, models or webview needed.
const assert=require("node:assert/strict");
global.window={};
const policy=require("../desktop/offline/autopilot.js");
assert.equal(policy,window.Autopilot);
const {rankValidated,classify,failure,review}=policy;

async function test() {
  assert.equal(rankValidated([{role:"a",score:null},{role:"b",score:3},{role:"c",score:0}]),"c");
  assert.equal(rankValidated([{role:"a",score:2},{role:"b",score:2}]),"a");
  assert.equal(rankValidated([{role:"a",score:-1},{role:"b",score:"1"},{role:"c",score:Infinity}]),null);
  assert.throws(()=>rankValidated([{role:"a",score:null},{role:"a",score:2}]));
  assert.equal(classify("Negative result. No change.\nAutopilot: READY").action,"continue");
  assert.equal(classify("Autopilot: REVIEW").action,"council");
  assert.equal(classify("Autopilot: HUMAN\nAutopilot: READY").action,"human");
  assert.equal(classify("Autopilot: unknown").action,"human");
  assert.equal(classify("请注意，需要额外预算。").action,"human");
  assert.equal(classify("I need your approval.\nAutopilot: REVIEW").action,"human");
  assert.equal(classify("Conflicting evidence.\nAutopilot: READY").action,"council");
  const deadline=Date.now()+60000;
  for (const message of ["Network lost","The native agent timed out.","Codex did not complete this turn. Check your account and connection."]) {
    assert.equal(failure(Error(message),0,deadline).action,"retry");
    assert.equal(failure(Error(message),1,deadline).action,"human");
    assert.equal(failure(Error(message),0,0).action,"stop");
  }
  for (const message of ["Permission denied after network timeout","Authentication required","Unrecognized failure","Turn stopped."])
    assert.notEqual(failure(Error(message),0,deadline).action,"retry");

  const calls=[];
  const task={id:"abc",answer:"Conflicting evidence",private:"not for review"};
  const run=async(overrides={},verdicts={})=>{
    calls.length=0;
    return review({task,token:"scope",deadline,council:true,call:async(action,body)=>{
      assert.equal(action,"planExpert");
      assert.deepEqual(Object.keys(body).sort(),["id","role","token"]);
      assert.equal(body.id,"abc");assert.equal(body.token,"scope");
      calls.push(body.role);
      return {text:JSON.stringify({verdict:verdicts[body.role]||"continue",reason:"Example"})};
    },...overrides});
  };
  assert.equal((await run({council:false})).action,"human");assert.equal(calls.length,0);
  assert.equal((await run({task:{answer:"Routine finding"}})).action,"continue");assert.equal(calls.length,0);
  assert.equal((await run({task:{answer:"Autopilot: HUMAN"}})).action,"human");assert.equal(calls.length,0);
  assert.equal((await run({deadline:0})).action,"stop");assert.equal(calls.length,0);
  const result=await run();
  assert.deepEqual(calls,["method","evidence","challenge"]);
  assert.equal(result.action,"continue");
  assert.match(result.reason,/unverified/);
  assert.equal((await run({},{method:"challenge"})).action,"human");
  assert.equal(calls.length,3);
  assert.equal((await run({},{method:"human"})).action,"human");
  assert.equal(calls.length,1);
  assert.equal((await run({stopping:()=>calls.length===1})).action,"stop");
  assert.equal(calls.length,1);
  for (const text of ["ok","null",'{"verdict":"continue","reason":"ok","permission":true}',
    '{"verdict":"continue","reason":""}','{"verdict":"accept","reason":"ok"}'])
    assert.equal((await run({call:async()=>({text})})).action,"human");
  assert.equal((await run({call:async()=>{throw Error("Private provider diagnostics");}})).action,"human");
  console.log("Autopilot routing, retry bounds, review isolation, dissent and validation ranking passed.");
}
test().catch(error=>{console.error(error);process.exitCode=1;});
