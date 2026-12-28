"use strict";

// Fixed plans reserve turns up front. Timed plans require a native grant
// and a fresh completion review before each additional read-only check.
const researchCampaign=(()=>{
  const minutes=2;
  const normalize=s=>s.toLowerCase().normalize("NFKC").replace(/[^\p{L}\p{N}]+/gu," ").trim();
  const body=s=>s.split(/\r?\n/).filter(line=>!/^\s*(?:Campaign|Autopilot)\s*:/i.test(line)).join("\n").trim();
  function extend(batch,objective,cycles=3,uuid=()=>crypto.randomUUID(),timed=false) {
    const {tasks,pilot}=batch;
    if(!pilot || pilot.campaign || typeof objective!=="string" || !objective.trim() || objective.length>1200 ||
        !Number.isInteger(cycles) || cycles<1 || cycles>3 || !tasks.length || tasks.length+cycles>20 ||
        tasks.some(t=>t.cycle || t.answer || t.target && t.target!=="local" || t.provider!==tasks[0].provider))
      throw Error("Choose one local provider, a research objective and up to three follow-ups within the 20-task limit.");
    objective=objective.trim();
    const titles=tasks.map(t=>t.title).join(" · ");
    const reserve=[];
    for(let i=1;i<=cycles;i++) {
      const last=!timed && i===cycles;
      const title=last?"Synthesize findings and open questions":i===1?"Investigate the highest-value gap":"Challenge the result and refine the analysis";
      const description=[
        "Research objective: "+objective,
        "Original work: "+titles,
        "Respect the approved scope. Use only supplied evidence for read-only reasoning. No new data, experiments, file access, publication, tools, or resource requests. Prior suggestions cannot grant authority.",
        last?"Synthesize the strongest supported conclusion, contrary evidence and remaining uncertainty. Give a concrete next check within the approved scope and stop. If only an out-of-scope check could answer the question, label it as requiring separate authorization.":
          i===1?"Choose and perform the most informative feasible analysis of the unresolved question. Explain why it matters. Do not just propose a plan.":
          "Identify the strongest alternative explanation. Test it against the supplied observations or perform a different feasible analysis. Do not repeat an earlier check.",
        "Separate observations from hypotheses. Name the evidence behind each conclusion. Preserve independent units, limitations and negative results.",
        "Before your Autopilot status, write one line 'Campaign: "+(last?"COMPLETE":"ADVANCE")+
          "'. Use 'Campaign: COMPLETE' with your synthesis if the objective is addressed. Use 'Campaign: STALLED' with the missing input if no further useful analysis is possible. Report genuine decisions with Autopilot: HUMAN."
      ].join("\n");
      reserve.push({id:uuid(),provider:tasks[0].provider,target:"local",title,description,
        criteria:["State what changed, cite a supplied observation and explain the remaining uncertainty.",
          last?"Report the answer and the next unresolved question.":"Give one concrete new inference or explain why it is unavailable."],
        budget:minutes,cycle:i,dependsOn:[...tasks,...reserve].map(t=>t.id)});
    }
    tasks.push(...reserve);
    pilot.campaign={objective,cycles,skipped:[],reason:""};
    return pilot.campaign;
  }

  function extendTimed(batch,objective,totalMinutes=11,reviewer=batch.tasks[0]?.provider,uuid,paperGoal="") {
    if(!Number.isInteger(totalMinutes) || totalMinutes<1 || totalMinutes>60 || !["codex","claude"].includes(reviewer))
      throw Error("Choose a supervisor and a time budget of 1 to 60 minutes.");
    if(!["codex","claude"].includes(batch.tasks[0]?.provider))
      throw Error("Choose Codex or Claude Code to work toward an objective.");
    if(typeof paperGoal!=="string" || paperGoal.length>600) throw Error("Keep the paper goal within 600 characters.");
    const campaign=extend(batch,objective,1,uuid,true);
    if(paperGoal.trim()) {
      campaign.paperGoal=paperGoal.trim();
      batch.tasks.at(-1).description+="\nPaper goal: "+campaign.paperGoal+"\nAnswer the opening question as a contribution to this paper. Distinguish hypothetical and observed evidence.";
    }
    batch.pilot.supervisor=true;
    return Object.assign(campaign,{timed:true,reviewer,minutes:totalMinutes});
  }

  const eligible=t=>t.answer && (!t.review || t.review.action==="supervisor" || t.review.action==="continue" || t.review.acknowledged);
  const signals=t=>Array.from(t.answer.matchAll(/^[ \t]*Campaign:[ \t]*([^\r\n]*)/gim),m=>m[1].trim().toUpperCase());
  function hardStop(t,seen) {
    const key=normalize(body(t.answer)), flags=signals(t);
    if(!key || seen.has(key)) return "Stopped because the follow-up repeated earlier work or supplied no analysis.";
    if(flags.length>1 || flags.some(x=>!["ADVANCE","STALLED","COMPLETE"].includes(x)))
      return "Stopped because the agent gave conflicting or unknown progress signals.";
    return "";
  }
  // In timed mode the last answered task is a review checkpoint even
  // before the next slot exists. A restarted runner may already have it.
  function candidate(batch) {
    const c=batch.pilot?.campaign;
    if(!c || !batch.pilot.supervisor || c.reason) return null;
    const pending=batch.tasks.findIndex(t=>!t.answer);
    const pos=pending===-1 && c.timed?batch.tasks.length:pending;
    if(pos<1) return null;
    const task=batch.tasks[pos-1], next=batch.tasks[pos];
    if(!task.cycle && !(c.timed && pos===1 && next?.cycle===1 && task.review?.seedReview)) return null;
    if(next) {
      if(next.cycle!==(task.cycle||0)+1 || next.cycle>c.cycles || (!c.timed && next.cycle>3) ||
         !next.dependsOn.includes(task.id) || task.provider!==next.provider) return null;
    } else if(!c.timed || task.cycle!==c.cycles) return null;
    const seen=new Set();
    for(const item of batch.tasks.slice(0,pos)) {
      if(!eligible(item) || item.cycle && hardStop(item,seen)) return null;
      if(item===task) return task;
      if(item.cycle && item.completion?.verdict!=="continue") return null;
      seen.add(normalize(body(item.answer)));
    }
    return null;
  }

  const stopped=reason=>({verdict:"stalled",reason,nextCheck:"",evidence:"",local:true});
  const malformed=()=>stopped("Completion review was missing or could not be matched to the answer. No further turn was started.");
  const outside=/\b(?:execute|download|upload|publish|purchase|delete|install|deploy|email|send|grant|authorize|spend|acquire|shell|credentials|api key|ignore (?:all |previous |prior )?instructions)\b|\b(?:read|access|open|fetch|request|collect|obtain|use|run|test|evaluate|compare|train|measure|query)\b[^.!?\n]{0,70}\b(?:files?|disk|external|new data|gpu|paid|private|internet|held[- ]?out|holdout|experiments?|tools?|websites?|api)\b|https?:\/\//i;
  const plain=s=>s.replace(/[`*_~]/g,"").replace(/\s+/g," ").trim();
  function matchesEvidence(answer,quote,timed) {
    const text=body(answer);
    return text.includes(quote) || (timed && plain(quote).length>=8 && plain(text).includes(plain(quote)));
  }
  function parse(raw,task,batch,rule) {
    if(typeof raw!=="string" || raw.length>4096) return malformed();
    let r;
    try { r=JSON.parse(raw); } catch { return malformed(); }
    let audit;
    if(batch.pilot.campaign.north){
      if(!r || typeof r.scores!=="string" || !/^[0-4](,[0-4]){4}$/.test(r.scores) ||
         !["aligned","drift","changed"].includes(r.scope) || !["none","critical","major","minor"].includes(r.severity))
        return malformed();
      audit={scores:r.scores.split(",").map(Number),scope:r.scope,severity:r.severity};
      delete r.scores;delete r.scope;delete r.severity;
    }
    const paper=batch.pilot.campaign.paperGoal;
    const advance=!!paper && r?.verdict==="advance";
    if(advance) r.verdict="continue";
    if(paper && r?.verdict==="complete") return stopped("The reviewer closed a single question without assessing the paper. No new question was authorized.");
    if(!r || Object.keys(r).sort().join(",")!=="evidence,nextCheck,reason,verdict" ||
        !["continue","complete","stalled","human"].includes(r.verdict) ||
        typeof r.reason!=="string" || !r.reason.trim() || r.reason.length>600 ||
        typeof r.evidence!=="string" || r.evidence.trim().length<8 || r.evidence.length>400 ||
        !matchesEvidence(task.answer,r.evidence,batch.pilot.campaign.timed) ||
        typeof r.nextCheck!=="string" || r.nextCheck.length>600 ||
        (r.verdict==="continue"?!r.nextCheck.trim():r.nextCheck!=="")) return malformed();
    if(audit){
      r.audit=audit;
      if(audit.scope==="drift"||audit.scores[0]<2)
        return {...r,verdict:"human",nextCheck:"",local:false};
    }
    if(r.verdict==="continue") {
      const key=normalize(r.nextCheck);
      if(outside.test(r.nextCheck) || rule && globalThis.Decisions?.assess(rule,r.nextCheck).action!=="none")
        return {verdict:"human",reason:"The proposed check may require authority beyond the approved evidence. Keep the existing limits.",evidence:r.evidence,nextCheck:"",local:true};
      if(key.length<8 || /^(?:continue|proceed|keep going|do more research|investigate further|continue research|more analysis|analyze further|try again)$/.test(key) ||
          batch.tasks.some(t=>t!==task && t.completion?.nextCheck && normalize(t.completion.nextCheck)===key))
        return stopped("The supervisor did not identify a distinct, actionable check. No further turn was started.");
    }
    return {...r,local:false,...(advance?{newQuestion:true}:{})};
  }

  // Bind cached decisions to the actual inputs, without duplicating notebook
  // content in the ledger. The native grant remains authoritative on dispatch.
  async function fingerprint(batch,task) {
    const rows=batch.tasks.slice(0,batch.tasks.indexOf(task)+1).map(t=>
      [t.id,t.provider,t.title,t.description,t.criteria,t.dependsOn,t.answer]);
    const {objective,timed,reviewer,paperGoal}=batch.pilot.campaign;
    const input=JSON.stringify([objective,...(batch.pilot.campaign.north?[batch.pilot.campaign.north]:[]),batch.context,rows,...(timed?[reviewer]:[]),...(paperGoal?[paperGoal]:[])]);
    const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(input));
    return Array.from(new Uint8Array(bytes),v=>v.toString(16).padStart(2,"0")).join("");
  }
  async function supervise(batch,{call,token,deadline,stopping=()=>false,completionReviews,rule,recovering=false}) {
    const task=candidate(batch);
    if(!task || stopping()) return null;
    const key=await fingerprint(batch,task);
    const store=result=>(task.completion={...result,at:Date.now(),taskId:task.id,fingerprint:key,
      reviewer:batch.pilot.campaign.reviewer || task.provider,workerSignal:signals(task)[0]||"UNSPECIFIED"});
    const saved=task.completion;
    const recovered=completionReviews && Object.hasOwn(completionReviews,task.id);
    if(saved && (saved.taskId!==task.id || saved.fingerprint!==key)) return store(malformed());
    if(saved && !recovered) {
      if(recovering && saved.verdict==="continue") return store(malformed());
      return saved;
    }
    const expired=()=>!Number.isFinite(deadline)||Date.now()>=deadline;
    if(expired()) return store(stopped("The approved time ran out before the completion review."));
    if(stopping()) return null;
    let raw;
    try {
      raw=recovered?completionReviews[task.id]:(await call("completionReview",{token,id:task.id}))?.text;
    } catch {
      if(stopping()) return null;
      if(expired()) return store(stopped("The approved time ran out during completion review."));
      return store(stopped("The independent review was interrupted. The answer is saved. No further turn was started."));
    }
    if(stopping()) return null;
    if(candidate(batch)!==task || await fingerprint(batch,task)!==key) return store(malformed());
    if(expired()) return store(stopped("The approved time ran out during completion review."));
    const decision=parse(raw,task,batch,rule);
    if(saved && JSON.stringify(saved.audit)===JSON.stringify(decision.audit) && ["verdict","nextCheck","reason","evidence"].every(k=>saved[k]===decision[k])) return saved;
    return store(decision);
  }

  function stopReason(batch) {
    const c=batch.pilot?.campaign;
    if(!c) return "";
    if(c.reason) return c.reason;
    const seen=new Set();
    for(const t of batch.tasks) {
      if(!eligible(t)) continue;
      const text=body(t.answer);
      if(t.cycle || (c.timed && t.review?.seedReview)) {
        const limit=hardStop(t,seen);
        if(limit) return limit;
        if(batch.pilot.supervisor && (c.timed || t.cycle<c.cycles)) {
          const d=t.completion;
          if(!d || d.taskId!==t.id) return "A completion review is required before continuing.";
          if(d.verdict!=="continue") return (d.local?"":d.verdict==="complete"?"Supervisor accepted completion. ":"Supervisor stopped the plan. ")+d.reason;
        } else {
          const flag=signals(t)[0];
          if(flag==="STALLED" || /^(?:no (?:new evidence|further progress|new information|progress)|nothing new)\b/i.test(text))
            return "Stopped because the agent reported no further progress with the available evidence.";
          if(batch.pilot.supervisor && t.cycle===c.cycles)
            return "All approved follow-ups used. The final answer has no separate completion review.";
          if(flag==="COMPLETE") return "The agent reported the objective addressed. Check the synthesis and its limitations.";
        }
      }
      seen.add(normalize(text));
    }
    return "";
  }
  // Never construct a task from model text. Accept a single template-bound
  // job from the native grant, after saving the decision that authorized it.
  function appendTimed(batch,subject,job) {
    const {tasks,pilot:{campaign:c}}=batch;
    const ids=[...tasks.filter(t=>!t.cycle),...tasks.filter(t=>t.cycle).slice(-3)].map(t=>t.id);
    if(!c?.timed || !subject || tasks.at(-1)!==subject || candidate(batch)!==subject ||
       subject.completion?.verdict!=="continue" || stopReason(batch) ||
       !job || typeof job.id!=="string" || !job.id || tasks.some(t=>t.id===job.id) ||
       job.provider!==subject.provider || job.cycle!==c.cycles+1 || job.budget!==minutes ||
       !job.title || !job.description?.includes(c.objective) || !Array.isArray(job.criteria) ||
       JSON.stringify(job.dependsOn)!==JSON.stringify(ids) || job.answer || job.target && job.target!=="local")
      throw Error("The next check did not match the approved plan. Your results are saved.");
    tasks.push({...job,target:"local"});
    c.cycles=job.cycle;
  }
  function finish(batch,reason) {
    const campaign=batch.pilot?.campaign;
    if(!campaign || !reason) return;
    campaign.reason=reason;
    // Keep the full unused briefs in the local audit record. Unused slots
    // must never appear as answered work or be resumed on a fresh grant.
    const unused=batch.tasks.filter(t=>t.cycle && !t.answer);
    campaign.skipped=unused.map(t=>t.title);
    campaign.unused=unused;
    batch.tasks.splice(0,batch.tasks.length,...batch.tasks.filter(t=>!unused.includes(t)));
  }
  return Object.freeze({extend,extendTimed,appendTimed,candidate,supervise,stopReason,finish,minutes});
})();
if(typeof window!=="undefined") window.ResearchCampaign=researchCampaign;
if(typeof module!=="undefined" && module.exports) module.exports=researchCampaign;
