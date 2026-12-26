"use strict";

// Rebuild from the encrypted notebook, so deleting a source or changing a
// review takes effect on the next draft. No global index or private chat scan.
window.ProjectMemory=(()=>{
  const restricted=/\b(?:development|dev)[- ]only\b|\b(?:no|without|exclude|avoid|never use|do not (?:use|run|access))\s+(?:any\s+)?(?:held[- ]?out|holdout)\b/i;
  const sensitive=/(?:-----BEGIN [^\n]*KEY-----|\b(?:password|secret|api[_ -]?key|access[_ -]?token|authorization)\s*[:=]|\b(?:sk-|ghp_|github_pat_|Bearer\s+)\S{8,}|\/(?:Users|Volumes|private|home|tmp)\/|file:\/\/)/i;
  function excerpt(value,limit) {
    const str=value.trim();
    if (str.length<=limit) return str;
    const n=Math.floor(limit*.6);
    return str.slice(0,n)+"\n[… excerpt …]\n"+str.slice(n-limit);
  }
  async function build(s,provider) {
    const rule=window.Decisions.scope(s);
    const rows=[], sources=new Set();
    let omitted=0,developmentOnly=false;
    for (const [b,batch] of (s.localRuns||[]).entries()) {
      for (const [i,t] of (batch.tasks||[]).entries()) {
        // Retain restrictions even when the original result is ineligible.
        if (restricted.test([t.title,t.description,...(t.criteria||[])].join("\n"))) developmentOnly=true;
        if (!t.answer) continue;
        if (rule?.conflict || !["codex","claude","copilot"].includes(provider) || t.provider!==provider ||
            t.review && t.review.action!=="continue" && !t.review.acknowledged ||
            rule && window.Decisions.assess(rule,t).action!=="none") { omitted++; continue; }
        if (t.workspace) {
          // Only join previously linked evidence by exact input program bytes.
          // Never extract a file, path, recovery transcript or sandbox output.
          if (t.workspace.integrity?.valid) for (const file of t.workspace.sources||[])
            if (/^[a-f0-9]{64}$/.test(file.sha256)) sources.add(file.sha256);
          omitted++; continue;
        }
        if (typeof t.answer!=="string" || !t.answer.trim() || sensitive.test(t.title+"\n"+t.answer) ||
            rule && window.Decisions.assess(rule,t.answer).action!=="none") { omitted++; continue; }
        const title=String(t.title||"Untitled").replace(/\s+/g," ").slice(0,150);
        const ref="Plan "+(s.localRuns.length-b)+" · Task "+(i+1)+" · "+title;
        rows.push({ref,answer:t.answer,provisional:!!t.review?.acknowledged});
      }
    }
    const reports=[];
    for (const record of s.experiments||[]) {
      if (!record.replay || record.interrupted || !record.snapshot?.entrypoint ||
          !sources.has(record.result?.input_sha256?.[record.snapshot.entrypoint])) continue;
      if (reports.length===3) { omitted++; continue; }
      const v=await window.ResearchEvidence.verify(record.result,record.replay,record.snapshot);
      if (v.bank) developmentOnly=true;
      if (rule && window.Decisions.assess(rule,v.summary).action!=="none") { omitted++; continue; }
      reports.push("Earlier run "+(s.experiments.length-s.experiments.indexOf(record))+
        " · Saved receipt check, same input script. "+v.summary+
        (v.bank?" Five development states from two incidents. Replay checks scoring only.":""));
    }
    // Keep the earliest result alongside recent findings under a fixed size
    // limit. A later answer never silently overwrites contrary evidence.
    const chosen=rows.length>6?[...rows.slice(0,5),rows.at(-1)]:rows;
    omitted+=rows.length-chosen.length;
    const text=[
      rule && !rule.conflict?"Saved comparison · "+rule.arms.join(" vs ")+" only.":"",
      developmentOnly?"Development only. No held-out data.":"",
      ...reports,
      ...chosen.map(row=>row.ref+" · "+(row.provisional?"Provisional":"Reported")+
        ", not independently verified\n"+excerpt(row.answer,1200))
    ].filter(Boolean).join("\n\n");
    return {text,provider,included:chosen.length,omitted,developmentOnly,receipts:reports.length};
  }
  return Object.freeze({build});
})();
