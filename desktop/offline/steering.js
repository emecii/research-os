"use strict";
// Vault-only review history. A review never confers a capability.
const researchSteering=(()=>{
  const axes=["Alignment","Rigor","Evidence","Reproducibility","Contribution"];
  const weights={critical:4,major:2,minor:1};
  const clean=(v,n)=>{
    if(typeof v!=="string"||!v.trim()||v.trim().length>n)throw Error("Enter a value of 1–"+n+" characters.");
    return v.trim();
  };
  const now=()=>new Date().toISOString();
  const uid=()=>crypto.randomUUID();
  function start(s,objective,plan){
    if(s.steering)throw Error("Fork this project to change its original scope.");
    return s.steering={objective:clean(objective,1200),plan:clean(plan,1200),branch:"Main",rounds:[],decisions:[]};
  }
  function summary(s){
    const g=s.steering, rounds=g?.rounds||[], reset=g?.decisions.at(-1)?.after||0;
    const open=new Map();
    let best=null,streak=0,gate="",closedWeight=0,totalWeight=0;
    for(const [i,r] of rounds.entries()){
      for(const n of r.notes){
        open.set(n.id,n); totalWeight+=weights[n.severity];
      }
      for(const id of r.resolved)if(open.has(id)){
        closedWeight+=weights[open.get(id).severity];open.delete(id);
      }
      const improved=["Baseline","Improved"].includes(r.status);
      if(improved)best=r;
      if(i<reset)continue;
      streak=improved?0:streak+1;
      if(r.drift)gate="The review flagged a change of direction. Confirm the original scope or fork a new branch.";
      if(!gate&&streak>=3)gate="Three reviews without a stronger checkpoint. Choose a different test or fork a branch.";
    }
    return {best,latest:rounds.at(-1)||null,streak,gate,open:[...open.values()],closedWeight,totalWeight};
  }
  function record(s,r){
    const g=s.steering;
    if(!g)throw Error("Set the research direction first.");
    if(r.taskId&&g.rounds.some(t=>t.taskId===r.taskId))return g.rounds.find(t=>t.taskId===r.taskId);
    const {best,open,gate}=summary(s);
    if(gate)throw Error(gate);
    if(!Array.isArray(r.scores)||r.scores.length!==5||!r.scores.every(x=>Number.isInteger(x)&&x>=0&&x<=4)
      ||typeof r.comparable!=="boolean"||typeof r.drift!=="boolean")throw Error("Use the original five review criteria.");
    if(r.taskId && best?.taskId && best.source!==r.source)r={...r,comparable:false};
    const evidence=clean(r.evidence,600),resolved=[...new Set(r.resolved||[])];
    const drift=r.drift||r.scores[0]<2;
    if(resolved.length&&(drift||!r.comparable||resolved.some(id=>!open.some(n=>n.id===id))))
      throw Error("Only close open findings with comparable, in-scope evidence.");
    const notes=(r.notes||[]).map(n=>{
      if(!Object.hasOwn(weights,n.severity))throw Error("Unknown severity.");
      return {id:uid(),text:clean(n.text,400),severity:n.severity};
    }).filter((n,i,a)=>!open.some(x=>x.text===n.text&&x.severity===n.severity&&!resolved.includes(x.id)) &&
      a.findIndex(x=>x.text===n.text&&x.severity===n.severity)===i);
    if(notes.length>12)throw Error("Record up to 12 issues per review.");
    const delta=r.scores.map((x,i)=>x-(best?.scores[i]??x));
    const up=delta.some(x=>x>0),down=delta.some(x=>x<0);
    const critical=notes.some(n=>n.severity==="critical")||open.some(n=>n.severity==="critical"&&!resolved.includes(n.id));
    const status=drift?"Off track":!r.comparable?"Not comparable":critical?"Regression":!best?"Baseline":
      down?(up?"Mixed":"Regression"):up?"Improved":"Unchanged";
    const row={id:uid(),at:now(),evidence,notes,resolved,drift,comparable:r.comparable,status,
      score:5*r.scores.reduce((a,b)=>a+b,0),scores:[...r.scores],delta,source:r.source||"Manual",
      taskId:r.taskId||null,answer:r.answer||""};
    g.rounds.push(row);
    return row;
  }
  function resume(s,reason){
    if(!summary(s).gate)throw Error("No pending decision.");
    const g=s.steering;
    g.decisions.push({at:now(),reason:clean(reason,500),after:g.rounds.length});
  }
  function fork(s,branch,objective,plan,id=uid()){
    const name=clean(branch,60),best=summary(s).best;
    const child={id,title:name,updated:now(),draft:"",messages:[]};
    const g=start(child,objective,plan);
    g.branch=name;g.parent={session:s.id,checkpoint:best?.id||null};
    if(best)child.messages.push({id:uid(),role:"note",at:now(),text:"Branch starting evidence · "+best.evidence+
      (best.answer?"\n\n"+best.answer:"")});
    return child;
  }
  return Object.freeze({axes,start,summary,record,resume,fork});
})();
if(typeof window!=="undefined")window.researchSteering=researchSteering;
if(typeof module!=="undefined")module.exports=researchSteering;
