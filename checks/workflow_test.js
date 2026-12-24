"use strict";
// Run with node checks/workflow_test.js. No provider, lab or Docker required.
const assert=require("node:assert/strict");
global.window={};
require("../desktop/offline/workflow.js");
const {plan,run,route}=window.ResearchFlow;
function sample() {
  return {runtime:"monty",files:[
    {name:"experiment.py",content:'import json, csv\nfrom pathlib import Path\nPath("output/table.csv").write_text("A")\n'},
    {name:"input.csv",content:"secret input",privateNote:"private note"}
  ],privateNote:"private note",image_id:"imported image",record:{verdict:"accepted"}};
}
const receipt={exit_code:0,files:[],image_id:"monty:1.7.0"};
const verify=(a,b)=>({same:a.exit_code===b.exit_code,ok:a.exit_code===0});
const synthesize=v=>v.same&&v.ok?"matched":"inspect";
const handlers={verify,synthesize,execute:()=>receipt};
const transient=()=>Object.assign(Error("busy"),{code:"RUNNER_BUSY"});

async function test() {
  const broken={entrypoint:"experiment.py",files:[{name:"experiment.py",content:"print(math.sqrt(4))"}]};
  assert.equal(window.ResearchFlow.missingImport(broken),"math");
  const scripts=[];
  const repaired=await run(broken,{...handlers,budget:{maxRuns:3,repair:"math"},execute:data=>{
    scripts.push(data.files[0].content);
    return scripts.length===1?{...receipt,exit_code:1,stderr:"NameError: name 'math' is not defined"}:receipt;
  }});
  assert.equal(repaired.repair.failed.exit_code,1);
  assert.equal(repaired.runs,3);
  assert.deepEqual(scripts,["print(math.sqrt(4))","import math\nprint(math.sqrt(4))","import math\nprint(math.sqrt(4))"]);
  assert.equal(broken.files[0].content,scripts[0]);
  await assert.rejects(run(broken,{...handlers,budget:{maxRuns:3,repair:"os"}}),/Invalid repair/);
  const job=content=>({files:[{name:"experiment.py",content}]});
  assert.equal(route(sample()).runtime,"monty");
  assert.equal(route(job("from math import sqrt; import csv, json, hashlib")).runtime,"monty");
  assert.equal(route(job("import sqlite3")).runtime,"docker");
  assert.equal(route(job("from fractions import Fraction")).runtime,"docker");
  assert.equal(route(job("import csv # import numpy\nprint('from pandas import frame')")).runtime,"monty");
  assert.equal(route(job('"""\nimport scipy\n"""\nimport math')).runtime,"monty");
  for (const code of ["import pandas as pd", "import math, numpy as np", "from sklearn.metrics import f1_score",
                      "import csv; from torch import nn", "try: import pandas"]) {
    assert(route(job(code)).blocked);
    await assert.rejects(run(job(code),handlers),/Scientific Python/);
  }
  const profiles={science:{image_id:"sha256:demo",packages:{numpy:"2.0",pandas:"2.1","scikit-learn":"1.5",custom_arrays:"1.3"}},
      metal:{device:"Test device"}};
  for (const content of ["import numpy as np", "from pandas import DataFrame", "import sklearn", "import custom_arrays"]) {
    assert.equal(route(job(content),profiles).runtime,"science");
    const out=await run(job(content),{...handlers,profiles,execute:s=>{assert.equal(s.runtime,"science");return receipt;}});
    assert.equal(out.runs,2);
  }
  assert(route(job("import scipy"),profiles).blocked);
  const operation={entrypoint:"operation.json",files:[{name:"operation.json",content:JSON.stringify({operation:"add",a:[1],b:[2]})}]};
  assert(route(operation).blocked);
  assert.equal(route(operation,profiles).runtime,"metal");
  assert.deepEqual(plan(operation)[1].outputs,["result.json"]);
  await run(operation,{...handlers,profiles,execute:s=>{assert.equal(s.runtime,"metal");return receipt;}});
  await assert.rejects(run({...operation,runtime:"docker"},{...handlers,profiles}),/Metal requires/);
  await assert.rejects(run({...job("print(1)"),runtime:"metal"},{...handlers,profiles}),/Metal requires/);
  const helper=job("import helper");
  helper.files.push({name:"helper.py",content:"import helper, pandas"});
  assert(route(helper).blocked);
  assert(route(job("")).blocked);
  await run(job("import sqlite3"),{...handlers, execute:s=>{assert.equal(s.runtime,"docker");return receipt;}});
  const source=sample();
  const steps=plan(source);
  assert.deepEqual(steps.map(s=>s.id),["review","execute","replay","verify","synthesize"]);
  assert.deepEqual(steps[3].dependsOn,["execute","replay"]);
  assert.deepEqual(steps[1].outputs,["table.csv"]);
  assert.deepEqual(steps[1].requirements,["json","csv","pathlib"]);
  assert(!JSON.stringify(steps).includes("secret input"));
  assert.throws(()=>plan({files:[]}));
  const calls=[],events=[];
  const success=await run(source,{...handlers,execute:(snapshot,prior,ctx)=>{
    assert(!JSON.stringify(snapshot).includes("private note"));
    assert(!snapshot.image_id && !snapshot.record);
    assert.equal(snapshot.runtime,"monty");
    assert.equal(snapshot.files[1].content,"secret input");
    assert.equal(prior,calls.length?receipt:null);
    assert(ctx.remainingSeconds>0 && ctx.remainingSeconds<=50);
    assert.throws(()=>snapshot.files[1].content="changed");
    source.files[1].content="changed externally";
    calls.push(snapshot);
    return receipt;
  },progress:steps=>{
    events.push(steps.map(s=>s.status));
    steps[0].status="tamper";
    steps[0].dependsOn.push("tamper");
  }});
  assert.equal(success.runs,2);
  assert.equal(success.summary,"matched");
  assert.deepEqual(calls[0],calls[1]);
  assert.deepEqual(success.steps[0].dependsOn,[]);
  assert(events.at(-1).every(s=>s==="complete"));
  assert.deepEqual(events[0],["running","pending","pending","pending","pending"]);
  for (const maxRuns of [0,1,4,Infinity,"2"]) {
    await assert.rejects(run(sample(),{...handlers,budget:{maxRuns}}),/budget/);
  }
  for (const maxSeconds of [-1,0,Infinity,NaN]) {
    await assert.rejects(run(sample(),{...handlers,budget:{maxSeconds}}),/time limit/);
  }
  for (const failAt of [1,2]) {
    let count=0;
    const recovered=await run(sample(),{...handlers,budget:{maxRuns:3},execute:()=>{
      if (++count===failAt) throw transient();
      return receipt;
    }});
    assert.equal(recovered.runs,3);
    assert.equal(recovered.steps[failAt].attempts,2);
    assert.equal(recovered.summary,"matched");
  }
  await assert.rejects(run(sample(),{...handlers,budget:{maxRuns:3},execute:()=>{throw transient();}}),
    e=>e.partial.runs===2 && e.partial.steps[2].status==="blocked");
  await assert.rejects(run(sample(),{...handlers,execute:()=>{throw transient();}}),e=>e.partial.runs===1);
  await assert.rejects(run(sample(),{...handlers,budget:{maxRuns:3},execute:()=>{throw Error("busy");}}),
    e=>e.partial.runs===1);
  await assert.rejects(run(sample(),{...handlers,execute:()=>({})}),/Incomplete/);
  const failed=await run(sample(),{...handlers,budget:{maxRuns:3},execute:()=>({...receipt,exit_code:1})});
  assert.equal(failed.runs,2);
  assert.equal(failed.summary,"inspect");
  assert.deepEqual(failed.verdict,{same:true,ok:false});
  const pre=new AbortController();
  pre.abort();
  await assert.rejects(run(sample(),{...handlers,signal:pre.signal}),e=>e.name==="AbortError" && !e.partial.runs);
  const cancel=new AbortController();
  let stopped=false;
  await assert.rejects(run(sample(),{...handlers,signal:cancel.signal,execute:(_,prior,{signal})=>{
    if (!prior) return receipt;
    signal.addEventListener("abort",()=>stopped=true);
    cancel.abort();
    return new Promise(()=>{});
  }}),e=>e.name==="AbortError" && e.partial.first===receipt && !e.partial.replay &&
    e.partial.steps[2].status==="stopped" && e.partial.steps[3].status==="blocked");
  assert(stopped);
  let timedOut=false;
  await assert.rejects(run(sample(),{...handlers,budget:{maxSeconds:1},execute:(_,prior,{signal})=>{
    signal.addEventListener("abort",()=>timedOut=true);
    return new Promise(()=>{});
  }}),e=>e.name==="TimeoutError" && e.partial.runs===1);
  assert(timedOut);
  await assert.rejects(run(sample(),{...handlers,verify:()=>{throw Error("missing source");}}),
    e=>e.partial.steps[3].status==="failed" && e.partial.steps[4].status==="blocked" && !e.partial.summary);
  console.log("Workflow planning, privacy, bounded retries, immutable replay, verification, stop and timeout passed.");
}
test().catch(e=>{console.error(e);process.exitCode=1;});
