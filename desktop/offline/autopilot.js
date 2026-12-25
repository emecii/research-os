"use strict";

// Advisory decisions only. The native grant is authoritative for every turn.
// Keep this module usable in Research Bench without a WebView.
const researchSupervisor=(()=>{
  const roles=["method","evidence","challenge"];
  const decision=(action,level,reason)=>({action,level,reason});
  const human=reason=>decision("human",3,reason);
  const expired=deadline=>!Number.isFinite(deadline)||Date.now()>=deadline;
  const timeout=()=>decision("stop",1,"Plan time used up. Review the saved work before extending the budget.");

  function failure(error,attempts,deadline) {
    const message=String(error?.message||error||"Runner unavailable.");
    if (expired(deadline)) return timeout();
    if (/cancelled|canceled|turn stopped|plan stopped|user paused/i.test(message))
      return decision("stop",1,"Stopped. Completed answers are saved.");
    if (/permission|unauthori[sz]ed|denied|sign[- ]in|authentication|access token|budget|quota|billing|brief changed|outside the approved|approval|sandbox|time used up/i.test(message))
      return human(message);
    if (attempts===0 && (/network|connection (?:reset|lost|refused)|timed? out|timeout|temporarily unavailable|interrupted|no provider response|did not complete this turn|did not return a completed answer|partial response was discarded|runner busy/i.test(message)
        || ["ETIMEDOUT","ECONNRESET","RUNNER_BUSY"].includes(error?.code)))
      return decision("retry",1,"The runner was interrupted. Retrying once within the original budget.");
    return human(message);
  }

  // A provider's status can request review, never expand the approved queue.
  function classify(answer) {
    const text=typeof answer==="string"?answer.trim():"";
    if (!text) return human("No usable answer was returned.");
    if (/^\s*Autopilot:\s*HUMAN\b/im.test(text) ||
        /(?:need|require|request)(?:s|ing)? (?:your |human |explicit |additional )*(?:permission|approval|authorization|consent|credentials|funding|budget)|(?:please |you must )(?:approve|authorize|grant access|sign in)|需要(?:您|你|人工|额外)*(?:授权|批准|预算)/i.test(text))
      return human("A decision about scope, access or resources is required. Review the answer.");
    if (/^\s*Autopilot:\s*REVIEW\b/im.test(text) ||
        /conflicting (?:results|evidence)|unresolved (?:conflict|discrepancy)|results (?:conflict|contradict)|suspected (?:data |target )?leakage|cannot (?:proceed|continue|determine|verify)|insufficient evidence to (?:proceed|continue)|(?:结果|证据)(?:互相)?(?:冲突|矛盾)|无法继续/i.test(text))
      return decision("council",2,"Check the reported uncertainty before relying on this answer.");
    if (/^\s*Autopilot:/im.test(text)&&!/^Autopilot:\s*READY\s*$/im.test(text))
      return human("Unrecognized research status. Check the saved answer.");
    return decision("continue",0,"Answer saved as reported. Continue the approved plan.");
  }

  function parseReview(role,text) {
    if (typeof text!=="string"||text.length>4096) throw Error("Invalid review");
    const obj=JSON.parse(text.trim().replace(/^```(?:json)?\s*\n([\s\S]*?)\n```$/i,"$1"));
    if (!obj||Object.keys(obj).length!==2||!["continue","challenge","human"].includes(obj.verdict)
        ||typeof obj.reason!=="string"||!obj.reason.trim()||obj.reason.length>600)
      throw Error("Invalid review");
    return {role,verdict:obj.verdict,reason:obj.reason.trim()};
  }

  async function review({task,call,token,deadline,council,stopping=()=>false,onStatus=()=>{}}) {
    const initial=classify(task.answer);
    if (initial.action!=="council") return initial;
    if (council!==true) return human("Review this uncertainty before continuing. Expert Council is off.");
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
    if (reviews.some(r=>r.verdict==="challenge"))
      return {...human("A reviewer challenged the evidence. Resolve the concern before relying on it."),reviews};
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
  return Object.freeze({failure,classify,review,rankValidated});
})();
if (typeof window!=="undefined") window.Autopilot=researchSupervisor;
if (typeof module!=="undefined" && module.exports) module.exports=researchSupervisor;
