// Make a disposable approval fixture. Only verified aggregate counts leave this process.
"use strict";
const {randomUUID,webcrypto}=require("node:crypto");
global.crypto ||= webcrypto;
global.window={};
require("../desktop/offline/evidence.js");
const campaign=require("../desktop/offline/campaign.js");
(async()=>{
  const pack=JSON.parse(require("fs").readFileSync(process.argv[2],"utf8"));
  const {result,replay}=pack.record;
  const v=await window.ResearchEvidence.verify(result,replay,pack);
  if(!v.ok || v.science!=="no_repairs" || !v.bank) throw Error("Expected checked Bank pilot with zero repairs.");
  const boundary=process.argv[3]==="--simulate-boundary";
  const supervised=process.argv[3]==="--supervised";
  const batch={context:"Development only. Five paired states from two incidents. Ledger and scoring replay. "+
    ["K","K+V"].map(k=>k+" repaired "+Number(v.bank[k].within)+"/5 states.").join(" "),
    tasks:[{id:randomUUID(),title:"Audit the paired development ledger",provider:"codex",budget:1,dependsOn:[],
      description:"Give the observed paired repair difference in percentage points and the number of independent incident groups. Only do this descriptive calculation. Use 40 words or fewer.",
      criteria:["Give both denominators. Do not infer equivalence."]}],
    pilot:{council:false,state:"running",events:[],minutes:boundary?5:3}};
  if(supervised) {
    batch.pilot.supervisor=true;
    batch.pilot.minutes=5;
    batch.context+=" K+V changed code in "+v.transitions["K+V"].changed+"/5 states and exception classes in "+v.transitions["K+V"].changedError+"/5. No state mapping supplied.";
    campaign.extend(batch,"Determine what the aggregate observations imply about genuine progress. Bound overlap, construct a counterexample and explain the incident-level decision.",2,randomUUID);
  } else campaign.extend(batch,"Using only the audit, decide whether an improvement on new incidents has been established. State one limitation and the minimum next check. Do not run the check. Use under 90 words.",boundary?2:1,randomUUID);
  process.stdout.write(JSON.stringify(batch));
})().catch(e=>{console.error(e);process.exitCode=1});
