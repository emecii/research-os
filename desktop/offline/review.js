"use strict";

// A local preflight, never a claim of verification. Only inspect the task
// and the approved batch context locally. No notebook lookup, provider calls, or executable model output.
const scientificReview=(()=>{
  const words=["zero","one","two","three","four","five","six","seven","eight","nine","ten"];
  const number=value=>words.includes(value)?words.indexOf(value):Number(value);
  const plain=value=>String(value||"").toLowerCase().replace(/[*_`]/g,"");
  function conflict(task,context) {
    const brief=plain([context,task.description,...(task.criteria||[])].join("\n"));
    const answer=plain(task.answer);
    if (/\b(?:dev(?:elopment)?[ -]only|no held[ -]?out (?:evaluation|testing|data|runs?)|do not (?:use|run|test on) held[ -]?out)\b/.test(brief)
        && /\b(?:ran|evaluated|tested|validated|confirmed|verified) (?:\w+ ){0,3}(?:on |using )?(?:the )?held[ -]?out\b/.test(
          answer.replace(/\b(?:neither|not|never|no|wasn't|weren't|haven't|hasn't|cannot)\b[^.!?;\n]{0,60}/g,"")))
      return "The brief limits work to development data. Check the reported held-out evaluation and its provenance before reuse.";
    // Flag a positive assertion of independence only when the source provides
    // an explicit smaller cluster count. Repeated executions remain useful.
    const grouped=/\b(\w+) (?:[a-z]+ ){0,3}(?:states|failures|runs|observations|samples|trials) (?:from|across|within) (\w+) (?:[a-z]+ ){0,2}(incidents|cases|subjects|projects|datasets)\b/g;
    for (const [,n,k,unit] of brief.matchAll(grouped)) {
      const total=number(n),groups=number(k);
      if (!(Number.isSafeInteger(total) && Number.isSafeInteger(groups) && total>groups && groups>0)) continue;
      for (const m of answer.matchAll(/\b(\w+) (?:statistically )?independent (?:states|failures|runs|observations|samples|trials|cases|incidents|examples|data points)\b/g)) {
        if (number(m[1])!==total || /\b(?:not|never|avoid|isn't|aren't|cannot|no)\b[^.!?\n]{0,45}$/.test(answer.slice(Math.max(0,m.index-60),m.index))) continue;
        return "The brief groups "+total+" observations within "+groups+" "+unit+". Check the independence claim and report results by group before reuse.";
      }
    }
    return null;
  }
  function material(task) {
    const text=plain(task.answer);
    return /\b(?:significant(?:ly)?|generalizes?|outperforms?|causal|superior|proves?|replicated|reproduced|validated|improves?|improved|independent samples|held[ -]?out|confidence interval)\b|\d\s*(?:%|\/\s*\d|percentage points)|\bp\s*[<=>]\s*0?\.|显著|证明|泛化|提升|独立样本|复现/.test(text)
      || /\b(?:synthesi[sz]e|synthesis|findings|conclusions?|manuscript|evaluate|compare|analy[sz]e|analysis|interpret)\b|综合|结论|评估|比较|分析/.test(plain(task.title));
  }
  function summary(task) {
    const review=task?.review;
    if (!task?.answer || !review) return null;
    const reviews=review.reviews||[];
    const dissent=reviews.find(r=>r.verdict!=="continue");
    if (review.checks?.length) return {label:"Arithmetic checked",detail:review.reason};
    if (review.acknowledged) return {label:"Reviewed by you",detail:dissent?.reason||review.reason};
    if (review.action==="supervisor") return {label:task.completion?"Withheld":"Awaiting supervisor",
      detail:task.completion?.reason||review.reason};
    if (review.action!=="continue") return {label:review.action==="pending"?"Review pending":"Your decision needed",
      detail:dissent?.reason||review.reason||"Review in progress."};
    if (reviews.length===3 && !dissent) return {label:"Council supports reuse",detail:"Three separate reviews with the task provider. Findings remain unverified."};
    return {label:"Reported",detail:review.reason||"No independent review."};
  }
  return Object.freeze({conflict,material,summary});
})();
if (typeof window!=="undefined") window.ScientificReview=scientificReview;
if (typeof module!=="undefined" && module.exports) module.exports=scientificReview;
