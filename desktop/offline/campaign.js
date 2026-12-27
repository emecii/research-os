"use strict";

// The approval binds every read-only turn and prerequisite in advance. A
// response may shorten this reserve. It can never add a job or change a brief.
const researchCampaign=(()=>{
  const minutes=2;
  const normalize=s=>s.toLowerCase().normalize("NFKC").replace(/[^\p{L}\p{N}]+/gu," ").trim();
  const body=s=>s.split(/\r?\n/).filter(line=>!/^\s*(?:Campaign|Autopilot)\s*:/i.test(line)).join("\n").trim();
  function extend(batch,objective,cycles=3,uuid=()=>crypto.randomUUID()) {
    const {tasks,pilot}=batch;
    if(!pilot || pilot.campaign || typeof objective!=="string" || !objective.trim() || objective.length>1200 ||
        !Number.isInteger(cycles) || cycles<1 || cycles>3 || !tasks.length || tasks.length+cycles>20 ||
        tasks.some(t=>t.cycle || t.answer || t.target && t.target!=="local" || t.provider!==tasks[0].provider))
      throw Error("Choose one local provider, a research objective and up to three follow-ups within the 20-task limit.");
    objective=objective.trim();
    const titles=tasks.map(t=>t.title).join(" · ");
    const reserve=[];
    for(let i=1;i<=cycles;i++) {
      const last=i===cycles;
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

  // Recompute from saved replies on recovery, including the gap between saving
  // an answer and dispatching the next approved turn.
  function stopReason(batch) {
    if(!batch.pilot?.campaign) return "";
    const seen=new Set();
    for(const t of batch.tasks) {
      if(!t.answer || t.review && t.review.action!=="continue" && !t.review.acknowledged) continue;
      const text=body(t.answer), key=normalize(text);
      if(t.cycle) {
        const flags=Array.from(t.answer.matchAll(/^\s*Campaign:\s*(\w+)\s*$/gim),m=>m[1].toUpperCase());
        if(!key || seen.has(key)) return "Stopped because the follow-up repeated earlier work or supplied no analysis.";
        if(flags.length>1 || flags.some(x=>!["ADVANCE","STALLED","COMPLETE"].includes(x)))
          return "Stopped because the agent gave conflicting or unknown progress signals.";
        if(flags[0]==="STALLED" || /^(?:no (?:new evidence|further progress|new information|progress)|nothing new)\b/i.test(text))
          return "Stopped because the agent reported no further progress with the available evidence.";
        if(flags[0]==="COMPLETE") return "The agent reported the objective addressed. Check the synthesis and its limitations.";
      }
      if(key) seen.add(key);
    }
    return "";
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
  return Object.freeze({extend,stopReason,finish,minutes});
})();
if(typeof window!=="undefined") window.ResearchCampaign=researchCampaign;
if(typeof module!=="undefined" && module.exports) module.exports=researchCampaign;
