"use strict";

// Advisory decisions only. The native grant is authoritative for every turn.
// Keep this module usable in Research Bench without a WebView.
const researchSupervisor=(()=>{
  const roles=["method","evidence","challenge"];
  const decision=(action,level,reason)=>({action,level,reason});
  const human=reason=>decision("human",3,reason);
  const boundary=reason=>({...human(reason),boundary:true});
  const expired=deadline=>!Number.isFinite(deadline)||Date.now()>=deadline;
  const timeout=()=>decision("stop",1,"Plan time used up. Review the saved work before extending the budget.");

  // Exhaustion applies to this task only. Never turn an account, consent,
  // expiry, or unknown failure into permission to try other providers.
  const exhausted=()=>decision("defer",1,"Runner interrupted twice. Resume to approve another attempt.");
  function failure(error,attempts,deadline) {
    const message=String(error?.message||error||"Runner unavailable.");
    if (expired(deadline)) return timeout();
    if (/cancelled|canceled|turn stopped|plan stopped|user paused/i.test(message))
      return decision("stop",1,"Stopped. Completed answers are saved.");
    if (/permission|unauthori[sz]ed|denied|sign[- ]in|authentication|access token|budget|quota|billing|brief changed|outside the approved|approval|sandbox|time used up/i.test(message))
      return human(message);
    if (/^Retry allowance used\./i.test(message)) return exhausted();
    if (/network|connection (?:reset|lost|refused)|timed? out|timeout|temporarily unavailable|interrupted|no provider response|did not complete this turn|did not return a completed answer|partial response was discarded|runner busy/i.test(message)
        || ["ETIMEDOUT","ECONNRESET","RUNNER_BUSY"].includes(error?.code))
      return attempts>0 ? exhausted() : decision("retry",1,"The runner was interrupted. Retrying once within the original budget.");
    return human(message);
  }

  // Only resolve a request to advance the existing queue. A model cannot use
  // "continue" to get past a blocker or supply the missing answer itself.
  const routine=/(?:^|[.!。！\n]\s*)(?:shall I (?:continue|proceed)|should I (?:continue|proceed)|would you like me to continue|continue|是否继续|要我继续吗)[?？]$/i;
  const authority=/(?:need|require|request)(?:s|ing)? (?:your |human |explicit |additional |more |an? )*(?:permission|approval|authorization|consent|credentials|funding|budget|access|tokens?|compute|GPU hours?)|(?:please |you must )(?:approve|authorize|grant access|sign in)|(?:(?:may|can|should|shall) (?:I|we)|would you like me to|please|do you want me to) [^\n?]{0,100}\b(?:publish|spend|upload|delete|share|access|change|expand|purchase|send|pay|buy|increase|extend|budget|tokens?|GPU|release)\b|需要(?:您|你|人工|额外)*(?:授权|批准|预算)|(?:是否|请)(?:发布|上传|增加预算|扩大范围)/i;
  const extraAuthority=/\b(?:approve|authorize|grant|permit|allow)\b[^.?!\n]{0,60}\b(?:additional|extra|access|funding|tokens|gpu|budget|spending|publication|upload|sharing|held[- ]out)\b|\b(?:can|may|should|shall) (?:we|i) (?:use|run|test|evaluate)\b[^.?!\n]{0,60}\b(?:held[- ]out|holdout|private|paid|gpu)\b|\b(?:permission|authorization|approval|funding) (?:is )?(?:required|needed)\b/i;
  // An explicit negative is not a request for authority. Preserve the rest
  // of the answer so a subsequent request still takes precedence.
  const asksAuthority=text=>{
    const positive=text.replace(/\b(?:do not|never|don't|don’t) (?:approve|authorize|permit|allow|grant)\b/gi,"").replace(/\b(?:do(?:es)? not|don’t|don't|doesn't|never) (?:need|require|request)\b/gi,"")
      .replace(/\bno (?:additional |new )?(?:permission|authorization|approval|funding) (?:is )?(?:required|needed)\b/gi,"");
    return authority.test(positive)||extraAuthority.test(positive);
  };
  const uncertainty=/conflicting (?:results|evidence)|unresolved (?:conflict|discrepancy)|results (?:conflict|contradict)|suspected (?:data |target )?leakage|cannot (?:proceed|continue|determine|verify)|insufficient evidence to (?:proceed|continue)|(?:结果|证据)(?:互相)?(?:冲突|矛盾)|无法继续/i;
  // A provider's status can request review, never expand the approved queue.
  function classify(answer) {
    const text=typeof answer==="string"?answer.trim():"";
    if (!text) return human("No usable answer was returned.");
    const statuses=Array.from(text.matchAll(/^[ \t]*Autopilot:[ \t]*(.*)$/gim),m=>m[1].trim().toUpperCase());
    if (asksAuthority(text))
      return boundary("The agent requested authority outside the current plan. Studio has not granted it.");
    if (statuses.includes("HUMAN"))
      return boundary("The agent requested a human decision beyond the current plan. No extra authority was granted.");
    if (statuses.length>1 || (statuses.length && !["READY","REVIEW"].includes(statuses[0])))
      return human("Conflicting or unrecognized research status. Check the saved answer.");
    if (statuses.includes("REVIEW") || uncertainty.test(text))
      return decision("council",2,"Check the reported uncertainty before relying on this answer.");
    const body=text.replace(/^[ \t]*Autopilot:[ \t]*READY[ \t]*$/im,"").trim();
    if (!body) return human("No usable answer was returned.");
    if (routine.test(body)) {
      const preceding=body.replace(routine,"").trim();
      if (!preceding || /^(?:ok|ready|done|yes|sure|completed)$/i.test(preceding))
        return human("The agent asked to continue without supplying a usable answer.");
      if (/\b(?:permission|consent|budget|funding|authorization|credentials|publish|upload|delete|share|private|approve|spend|additional resources|expand scope)\b/i.test(preceding))
        return human("Check scope and permissions before using the answer.");
      if (/\b(?:uncertain|disputed|inconclusive|conflict|leakage|unverified|missing evidence)\b/i.test(preceding))
        return decision("council",2,"Check the reported uncertainty before relying on this answer.");
      return decision("continue",1,"The answer included a routine continuation question. The existing plan already covers the next eligible task.");
    }
    return decision("continue",0,"Answer saved as reported. Continue the approved plan.");
  }

  function parseReview(role,text) {
    if (typeof text!=="string"||text.length>4096) throw Error("Invalid review");
    const obj=JSON.parse(text.trim().replace(/^```(?:json)?\s*\n([\s\S]*?)\n```$/i,"$1"));
    // A reviewer may request one bounded arithmetic test instead of a
    // scientific verdict. Never infer this from prose or accept executable code.
    if (obj?.verdict==="challenge" && obj.check==="percentages" && Object.keys(obj).length===2)
      return {role,verdict:"challenge",check:obj.check,reason:"Recalculate the reported percentages from the counts in the task brief."};
    if (!obj||Object.keys(obj).length!==2||!["continue","challenge","human"].includes(obj.verdict)
        ||typeof obj.reason!=="string"||!obj.reason.trim()||obj.reason.length>600)
      throw Error("Invalid review");
    // Do not let a contradictory label suppress a material objection.
    const verdict=asksAuthority(obj.reason)?"human":
      obj.verdict==="continue" && uncertainty.test(obj.reason)?"challenge":obj.verdict;
    return {role,verdict,reason:obj.reason.trim()};
  }

  // Every reported row must match a unique source row in the saved brief.
  // Check integer arithmetic at the displayed precision, rounding half up.
  // No claims about data quality, significance or experimental validity.
  function verifyPercentages(task) {
    const source=new Map(), checked=new Set();
    const counts=/^([\p{L}\p{N} +_.-]{1,64}):\s*(0|[1-9]\d{0,11})\s*\/\s*([1-9]\d{0,11})$/u;
    if (typeof task.description!=="string") return null;
    for (const line of task.description.split(/\r?\n/)) {
      const row=counts.exec(line.trim());
      if (!row) {
        if (/\d\s*\/\s*\d/.test(line)) return null;
        continue;
      }
      const [,name,n,d]=row;
      if (source.has(name) || BigInt(n)>BigInt(d) || source.size>=100) return null;
      source.set(name,[n,d]);
    }
    if (typeof task.answer!=="string") return null;
    const body=task.answer.trim().replace(/\r?\nAutopilot:[ \t]*REVIEW$/i,"");
    for (const line of body.split(/\r?\n/)) {
      if (line.length>160) return null;
      const result=/^(.+?)\s*=\s*(0|[1-9]\d{0,2})(?:\.(\d{1,4}))?%$/.exec(line.trim());
      if (!result) return null;
      const row=counts.exec(result[1]);
      if (!row) return null;
      const [,name,n,d]=row, sourceRow=source.get(name);
      if (checked.has(name) || !sourceRow || n!==sourceRow[0] || d!==sourceRow[1]) return null;
      const fraction=result[3]||"";
      const scaled=BigInt(n)*100n*(10n**BigInt(fraction.length));
      if ((2n*scaled+BigInt(d))/(2n*BigInt(d))!==BigInt(result[2]+fraction)) return null;
      checked.add(name);
    }
    return checked.size && checked.size===source.size ? {kind:"percentages",rows:checked.size} : null;
  }

  const science=typeof module!=="undefined" && module.exports?require("./review.js"):window.ScientificReview;
  function route(task,council,context,batch) {
    const initial=classify(task.answer);
    if (initial.action==="human") return initial;
    if (!science) return human("Scientific review is unavailable. Check this answer before continuing.");
    const conflict=science.conflict(task,context);
    if (conflict) return human(conflict);
    // Only an already approved timed reviewer can resolve this checkpoint.
    // Keep answers out of project memory until an evidence-bound verdict arrives.
    const c=batch?.pilot?.campaign;
    if (initial.action==="council" && !council && batch?.pilot?.supervisor===true &&
        c?.timed===true && !c.reason && ["claude","codex"].includes(c.reviewer) &&
        batch.tasks.includes(task) && (task.cycle || (batch.tasks[0]===task && batch.tasks[1]?.cycle===1)) &&
        /^[ \t]*Autopilot:[ \t]*REVIEW[ \t]*$/im.test(task.answer) &&
        task.answer.split(/\r?\n/).some(line=>line.trim() && !/^\s*(Campaign|Autopilot):/i.test(line)) &&
        !/conflicting (results|evidence)|suspected (data |target )?leakage|unresolved (conflict|discrepancy)|results (conflict|contradict)|(?:结果|证据)(?:互相)?(?:冲突|矛盾)/i.test(task.answer))
      return {...decision("supervisor",2,"Independent review required before using this provisional answer."),seedReview:!task.cycle};
    if (initial.action==="continue" && council===true && science.material(task))
      return decision("council",2,"Review the method, evidence and alternative explanations.");
    if (initial.action==="continue" && /\b(?:development[ -]only|no held[ -]?out)\b/i.test([task.description,context].join(" ")) &&
        /\b(?:compare|test|evaluate|validate|measure|run|check)\b[^.!?\n]{0,120}\bheld[ -]?out\b/i.test(task.answer))
      return decision("continue",1,"Held-out evaluation is outside this development plan. The suggestion grants no permission. Only approved read-only work may continue.");
    return initial;
  }

  async function review({task,batch,call,token,deadline,council,context,stopping=()=>false,onStatus=()=>{}}) {
    const initial=route(task,council,context,batch);
    if (initial.action!=="council") return initial;
    if (council!==true) {
      // An exact table can be checked without another turn. No narrative,
      // unmatched denominator or mixed answer may bypass scientific review.
      const check=verifyPercentages(task);
      if (check) return {...decision("continue",1,
        "Recalculated all "+check.rows+" percentages from the supplied counts. Source observations remain unverified."),checks:[check]};
      return human("Review this uncertainty before continuing. Expert Council is off.");
    }
    const reviews=[];
    const interrupted=()=>stopping()?decision("stop",1,"Expert review stopped. The answer is saved.")
      :expired(deadline)?timeout():null;
    // Serial, independent turns share one native runner. Never include one
    // member's reasoning, notebook content or a caller-specified prompt.
    for (const role of roles) {
      const stop=interrupted();
      if (stop) return {...stop,reviews};
      onStatus("Expert Council · "+role+" · "+(reviews.length+1)+" of 3");
      try {
        const result=await call("planExpert",{token,id:task.id,role});
        reviews.push(parseReview(role,result?.text));
      } catch {
        return {...(interrupted()||human("Expert review incomplete. Inspect the answer before continuing.")),reviews};
      }
      if (reviews.at(-1).verdict==="human")
        return {...human("A reviewer identified a decision outside the approved plan."),reviews};
    }
    const stop=interrupted();
    if (stop) return {...stop,reviews};
    const concerns=reviews.filter(r=>r.verdict==="challenge");
    if (concerns.length) {
      if (concerns.every(r=>r.check==="percentages")) {
        const check=verifyPercentages(task);
        if (check) return {...decision("continue",1,
          "Recalculated "+check.rows+" reported "+(check.rows===1?"percentage":"percentages")+" from the task brief. The arithmetic matched. The observations remain unverified."),reviews,checks:[check]};
        return {...human("The reported percentages could not be reconciled with every count in the task brief. Check the source rows and rounding."),reviews};
      }
      return {...human("A reviewer challenged the evidence. Resolve the concern before relying on it."),reviews};
    }
    return {...decision("continue",2,"Three independent reviews support proceeding. The finding remains unverified."),reviews};
  }

  // For quantitatively testable alternatives, prefer measured evidence over
  // votes. The caller provides development losses only, never held-out scores.
  function rankValidated(trials) {
    let best=null;
    const seen=new Set();
    for (const {role,score} of trials) {
      if (typeof role!=="string"||!role.trim()||seen.has(role)) throw Error("Expected distinct candidate roles.");
      seen.add(role);
      if (Number.isFinite(score)&&score>=0&&(!best||score<best.score)) best={role,score};
    }
    return best?.role??null;
  }
  return Object.freeze({failure,classify,route,review,rankValidated});
})();
if (typeof window!=="undefined") window.Autopilot=researchSupervisor;
if (typeof module!=="undefined" && module.exports) module.exports=researchSupervisor;
