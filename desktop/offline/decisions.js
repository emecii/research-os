"use strict";

// Notebook-local research intent only. A remembered comparison never grants
// provider access, compute time, permission to publish, or an extra turn.
const decisionMemory=(()=>{
  const arm=String.raw`[A-Za-z][A-Za-z0-9_-]{0,31}(?:\s*\+\s*[A-Za-z][A-Za-z0-9_-]{0,31}){0,3}`;
  const pair=new RegExp("^("+arm+")\\s+(?:vs\\.?|versus|against|and)\\s+("+arm+")$","i");
  const negativeList=new RegExp(
    "\\b(?:do not|don't|never|defer|exclude|excluding|without|skip|omit|no)\\s+"+
    "(?:(?:run|test|use|compare|implement|include|evaluate)\\s+)?"+arm+
    "(?:\\s+(?:and|or)\\s+"+arm+")*","gi");
  const clean=name=>name.replace(/\s*\+\s*/g,"+");
  const key=name=>clean(name).toLowerCase();
  const same=(a,b)=>a.length===b.length && a.every(x=>b.some(y=>key(x)===key(y)));
  const time=at=>typeof at==="number"?at:Date.parse(at);
  const veto=/^(?:i\s+)?(?:do not|don't|never|stop|withdraw|pause|cancel|revoke|reject|hold off on|no longer approve|unapprove|suspend)\b/i;
  const override=/^(?:replace|supersede|override) (?:the |my )?(?:previous |prior |earlier |old )?(?:scope|decision|approval|comparison)(?: with|:)\s*/i;
  function parse(row,source) {
    if (!row || typeof row.text!=="string" || row.imported || row.provider || row.recap ||
        row.synthetic || row.author && !["user","human"].includes(row.author) || row.role && row.role!=="user" ||
        /^(?:assistant|agent|import(?:ed)?|council|model|system|tool|reviewer|codex|claude)\b/i.test(String(row.source||"").trim())) return null;
    // Match a whole, short human statement. Never mine quotes, code blocks,
    // imported recaps, questions, pasted transcripts or embedded instructions.
    const text=row.text.trim();
    if (!text || text.length>250 || /[\n\r?？]/.test(text)) return null;
    const record={text,source,at:row.at??null};
    let phrase=text.replace(/[.!。]$/,"").trim();
    const replace=override.test(phrase);
    phrase=phrase.replace(override,"");
    const negative=veto.test(phrase);
    const intent=/^(?:i\s+)?(?:only\s+)?(?:approve|authorize|approved|allow|compare|run|test|use|limit (?:the )?(?:scope )?to|restrict (?:the )?(?:scope )?to|stick to|proceed with)(?:\s+only)?\s+/i;
    const explicit=intent.test(phrase) || replace;
    const comparative=/\b(?:vs|versus|against)\b/i.test(phrase);
    const exclusive=/\bonly$/i.test(phrase);
    const narrow=/^(?:i )?(?:only |(?:approve|authorize|allow|run|compare|test|use) only |limit |restrict |stick to )/i.test(phrase);
    phrase=phrase.replace(intent,"").replace(/^only\s+/i,"").replace(/\s+only$/i,"");
    const match=pair.exec(phrase);
    if (!negative && match && !/\b(?:not|never|except|no|reject|cancel|revoke|exclude)\b/i.test(phrase) &&
        (exclusive || narrow || replace) &&
        (explicit || comparative) && key(match[1])!==key(match[2])) {
      return {...record,arms:match.slice(1).map(clean),replace};
    }
    if ((negative && /\b(?:approve|approval|scope|comparison|experiment|run|test|compare|vs\.?|versus)\b|\+/i.test(text)) ||
        replace || /^(?:expand|change|update|widen) (?:the |my )?(?:scope|comparison|decision)\b/i.test(text) ||
        (explicit && /\b(?:vs|versus|against)\b/i.test(text))) return {...record,ambiguous:true};
    return null;
  }

  function scope(s) {
    const turns=(Array.isArray(s?.messages)?s.messages:[]).map((m,i)=>
      m?.role==="user"?parse(m,"Notebook · M"+(i+1)):null);
    const saved=(Array.isArray(s?.decisions)?s.decisions:[]).map(d=>
      parse(d,typeof d?.source==="string"?d.source.slice(0,120):"Saved decision"));
    const rows=[...turns,...saved].filter(Boolean);
    if (rows.every(r=>Number.isFinite(time(r.at)))) rows.sort((a,b)=>time(a.at)-time(b.at));
    let selected=null,disputed=false,latest=-Infinity;
    for (const row of rows) {
      const {text,source,at,arms}=row;
      const stamp=time(at);
      // An explicit replacement must postdate every known contrary record.
      // Older notebooks can lack dates. A new saved replacement is then the
      // only record that can supersede the undated conversation.
      const replaces=row.replace && (stamp>latest || latest===-Infinity && saved.includes(row));
      if (Number.isFinite(stamp)) latest=Math.max(stamp,latest);
      if (row.ambiguous) {
        disputed=true;
        if (selected) selected={...selected,conflict:true};
        continue;
      }
      disputed=!replaces && (disputed || !!selected && !same(selected.arms,arms));
      selected={text,source,at,arms,conflict:disputed};
    }
    return selected;
  }

  function assess(saved,task) {
    const none={action:"none",reason:"",excluded:[]};
    if (!saved || !Array.isArray(saved.arms) || saved.arms.length!==2 ||
        !saved.arms.every(x=>typeof x==="string" && x.trim())) return none;
    // A result can quote earlier work, compare metrics or contain source code.
    // Match explicit proposed actions in answers, never table labels as arms.
    const proposed=typeof task?.answer==="string"?task.answer.split(/\r?\n/)
      .filter(line=>/^\s*(?:[-*•]|\d+[.)])?\s*(?:(?:next step|proposal|recommendation)\s*:\s*)?(?:(?:I|we) (?:will|propose to|recommend|should) )?(?:implement|include|run|compare|evaluate|test|add|expand|use|switch to)\b/i.test(line))
      .join("\n"):"";
    const fields=typeof task==="string"?[task]:
      [task?.title,task?.description,...[task?.criteria].flat(),proposed];
    // Avoid treating explicit exclusions as requests to run those arms.
    // Never modify the brief itself or drop constraints when preparing a draft.
    const text=fields.filter(x=>typeof x==="string").join("\n").replace(negativeList," ");
    const allowed=saved.arms.map(key);
    const roots=new Set(allowed.map(x=>x.split("+")[0]));
    const found=new Map();
    const token=new RegExp("(?<![a-zA-Z0-9_+\\-])("+arm+")(?![a-zA-Z0-9_+\\-])","g");
    for (const [word] of text.matchAll(token)) {
      const id=key(word);
      if (roots.has(id.split("+")[0])) found.set(id,clean(word));
    }
    // Standalone comparisons like "Control vs Treatment vs Placebo" may
    // have no shared prefix. Only take named alternatives from a comparison.
    const chain=new RegExp("(?<![a-zA-Z0-9_+\\-])"+arm+"(?:\\s+(?:vs\\.?|versus|against)\\s+"+arm+")+","gi");
    for (const [group] of text.matchAll(chain)) {
      const names=group.split(/\s+(?:vs\.?|versus|against)\s+/i);
      if (!names.some(x=>allowed.includes(key(x)))) continue;
      // Metric headers such as “Gains vs K” are comparisons to a baseline.
      // For an additive family match the named variants above, not prose.
      if (roots.size===1 && allowed.some(id=>id.includes("+")) && names.length===2 &&
          !names.every(name=>roots.has(key(name).split("+")[0])) &&
          !/^(?:compare|evaluate|test|run|implement)\s/i.test(text.trim())) continue;
      for (const name of names) found.set(key(name),clean(name));
    }
    if (!found.size) return none;
    const excluded=[...found].filter(([id])=>!allowed.includes(id)).map(([,name])=>name);
    if (saved.conflict) return {action:"human",reason:"The notebook contains conflicting or withdrawn instructions. Confirm the comparison before continuing.",excluded};
    if (!excluded.length) return none;
    const comparison=saved.arms.join(" vs ");
    const variants=allowed.filter(x=>x.includes("+"));
    const overlap=(variants.length?variants:allowed).some(x=>found.has(x));
    if (!overlap) return {action:"human",reason:"This task would require a different comparison from "+comparison+".",excluded};
    return {action:"narrow",reason:"Keep "+comparison+" and defer "+excluded.join(", ")+" under the saved scope.",excluded};
  }
  return Object.freeze({scope,assess});
})();
if (typeof window!=="undefined") window.Decisions=decisionMemory;
if (typeof module!=="undefined" && module.exports) module.exports=decisionMemory;
