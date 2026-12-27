"use strict";

// Notebook-local decision receipts. They never authorize a turn or enter a prompt.
const decisionBriefs=(()=>{
  const compact=(value,n=240)=>String(value||"").replace(/\s+/g," ").trim().slice(0,n);
  const challenge=review=>review?.reviews?.find(r=>r.verdict==="human")||
    review?.reviews?.find(r=>r.verdict==="challenge");
  function record(batch,task,review,manual) {
    if (!batch?.pilot || !task?.id || !review || review.action==="pending") return;
    const rows=batch.pilot.decisions ||= [];
    const dissent=challenge(review);
    const actor=manual?"You":review.checks?.length?"Local verifier":
      dissent?"Council · "+dissent.role:review.reviews?.length===3?"Expert Council":"Studio";
    const row={taskId:task.id,title:compact(task.title,300),at:manual?.at||Date.now(),actor,
      action:manual?.action||review.action,level:manual?3:review.level??3,
      reason:compact(manual?.reason||dissent?.reason||review.reason,600)};
    rows.push(row);
    return row;
  }
  function rollback(batch,row) {
    if(row) batch.pilot.decisions=batch.pilot.decisions.filter(item=>item!==row);
  }
  const ledger=batch=>Array.isArray(batch?.pilot?.decisions)?batch.pilot.decisions.slice():[];
  // Keep untrusted provider prose separate from Studio's own recommendation.
  function describe(task) {
    const review=task.review||{}, objection=challenge(review);
    const request=review.boundary || objection?.verdict==="human";
    const criteria=compact(task.criteria?.join(" · "),320);
    const reason=compact(objection?.reason||review.reason,600);
    const line=String(task.answer||"").split(/\n|(?<=[.!?])\s+/)
      .find(v=>/\b(?:approv\w*|access|permission|budget|funding|spend|upload|publish|share|authoriz\w*|holdout|held[- ]out|gpu|credentials)\b|(?:许可|批准|授权|预算)/i.test(v));
    const excerpt=request?compact(line):"";
    if (request) {
      const source=reason+" "+excerpt;
      const topic=/\b(?:budget|quota|funding|spend|gpu|tokens|billing|purchase|compute)\b|预算/i.test(source)?"additional resources":
        /\b(?:publish|release|share|upload|send|disclose)\b|发布|上传/i.test(source)?"external sharing":
        /\b(?:credentials|access|permission|private|sign in)\b|授权/i.test(source)?"new access":"a change of scope";
      return {boundary:true,question:"How should we proceed without "+topic+"?",reason,excerpt,criteria,
        advice:"Keep the current limits or prepare an alternative using only the approved inputs. A new plan needs its own approval. This request cannot serve as evidence."};
    }
    if (/observations within/.test(reason)) return {question:"Can these observations be counted independently?",reason,criteria,
      advice:"Check the number of distinct incidents or groups. Keep this result on hold if repetitions were counted as independent evidence."};
    if (/held[- ]out/.test(reason)) return {question:"Does the claim stay within the approved data?",reason,criteria,
      advice:"Check the cited sample and authorized scope. Keep the claim on hold if its evidence is missing or outside that scope."};
    return {question:objection?"Is the disputed finding safe to reuse?":"Does this answer meet the task criteria?",reason,criteria,
      advice:objection?"Compare the objection with the evidence. Allow provisional use only if the concern does not affect the next task.":
        "Check the answer against the criteria. Hold incomplete work or allow provisional reuse with its limitations."};
  }
  return Object.freeze({record,rollback,ledger,describe});
})();
if(typeof window!=="undefined") window.DecisionBriefs=decisionBriefs;
if(typeof module!=="undefined" && module.exports) module.exports=decisionBriefs;
