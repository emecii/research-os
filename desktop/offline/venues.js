"use strict";
window.Venues=(()=>{
  const index=window.VenueIndex;
  const featured=[
    ["icml","Machine learning · statistical evaluation","01-14","01-22","6,552 accepted from 24,661 main-track submissions (26.6%).","Lead with the decision that can go wrong. Pair a sharp bound with a controlled comparison on identical evidence."],
    ["acl","Language models · NLP evaluation",null,"01-04","2,296 main papers from 12,148 unique ARR submissions (18.9%). Findings counted separately.","Explain why the language task matters. Separate instruction effects from parsing and test more than one model."],
    ["ijcai","AI agents · reasoning","01-04","01-11","","Trace a failure from a proposed change to the adoption decision. Include an unchanged agent as a control."],
    ["colt","Learning theory · statistical testing",null,"01-29","","State the null and sampling unit first. Give an attaining example and show exactly which assumption rules it out."]
  ];
  const lessons={
    "icml/keller26a":"Separate accuracy on a fixed benchmark from accuracy on new items. State which population the interval describes.",
    "icml/denisov-blanch26a":"Distinguish polling to choose an answer from voting to select a harness. Test correlated failures against the cheapest baseline.",
    "icml/suh26a":"Audit benchmark components separately. Show which decision changes survive corrections to the scorer.",
    "acl/1390":"Define the error event before promising statistical control. Which denominator counts a harmful adoption?",
    "acl/1321":"Separate learning how to critique from evaluating an already frozen critique prompt. Include a no-critique ablation.",
    "ijcai/422":"Turn observed failures into targeted stress tests and keep a separate reference set for generalization.",
    "ijcai/848":"Distinguish better proxy scores from actual compliance. Track regressions alongside improvements.",
    "colt/goel26a":"Ask whether the assumptions needed for the guarantee are testable on observed data.",
    "colt/wang26a":"Analyze behavior under the null separately. Avoid transferring a fixed-look guarantee to repeated monitoring."
  };
  let calendar,refreshed=false;
  const words=s=>s.toLowerCase().match(/[\p{L}\d]+/gu)||[];
  const clean=s=>typeof s==="string"?s.slice(0,180):"";
  function instant(s,zone){
    const parts=/^(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d)$/.exec(s);
    const offset=/^UTC([+-]\d{1,2})$/.exec(zone);
    const hours=zone==="AoE"?-12:zone==="UTC"?0:offset?Number(offset[1]):NaN;
    if(!parts || !(Math.abs(hours)<=14))return NaN;
    const utc=Date.parse(parts[1]+"T"+parts[2]+"Z");
    return Number.isFinite(utc)&&new Date(utc).toISOString().startsWith(parts[1])?utc-hours*3600000:NaN;
  }
  function community(list){
    const rows=[];
    for(const v of list){
      if(!clean(v?.title)||!Array.isArray(v.confs))continue;
      for(const c of v.confs){
        if(!Number.isInteger(c?.year)||!Array.isArray(c.timeline)||c.year<2027)continue;
        if(c.year===2027&&featured.some(([id])=>id===v.title.toLowerCase()))continue;
        for(const d of c.timeline){
          const end=instant(d?.deadline,c.timezone),start=instant(d?.abstract_deadline,c.timezone);
          if(!Number.isFinite(end)||d.abstract_deadline&&!Number.isFinite(start))continue;
          rows.push({name:clean(v.title)+" "+c.year,topic:clean(v.description),end,start,zone:c.timezone,
            dates:[d.abstract_deadline,d.deadline].filter(Boolean).map(x=>x.slice(0,10)),note:clean(d.comment)});
        }
      }
    }
    return rows.sort((a,b)=>(a.start||a.end)-(b.start||b.end));
  }
  // Match published titles offline. Never copy notebook excerpts into a URL or generated note.
  function related(book){
    const ignore=new Set("research question answer study result results task tasks plan agentic paper draft final report problem first from with this that over into using under about what when where more than between their does have through without towards can for and are via new how our the its large model models across all two one three four five few self supervised test exact step steps may use used next other work run runs now same different latest well only while full once get time data did had also previous last after before per has which score scores initial left below each support current open local code codex claude based was were these them will should would not both comparison compared no yes still being most but starting given make state please second more less cases like studies".split(" "));
    const tokens=text=>words(text).filter(t=>t.length>2&&!ignore.has(t)&&!/[0-9]/.test(t));
    const weights=new Map();
    function add(text,w){
      for(const t of new Set(tokens(text)))weights.set(t,(weights.get(t)||0)+w);
    }
    add(book.title||"",5);
    const saved=book.messages.filter(m=>(m.role==="user"||m.role==="note")&&!m.text.startsWith("## Conference study")).slice(-6);
    for(const m of saved)add(m.text.slice(0,2400),m.role==="user"?2:1);
    // Topic hints are editorial metadata for the small set of annotated examples.
    // Keep them distinct from literal title matches in the explanation.
    const tags={
      "icml/keller26a":"accuracy evaluation benchmark uncertainty statistics statistical estimator sampling estimates interval paired",
      "icml/denisov-blanch26a":"voting vote votes polling majority correlation correlated retry retries order",
      "icml/suh26a":"agent agents evaluation harness audit reliability scoring benchmark",
      "acl/1321":"improvement critique revision reasoning repair correction",
      "ijcai/422":"failures failure generalization stress benchmark evaluation",
      "colt/goel26a":"assumption assumptions noise testing hypothesis",
      "colt/wang26a":"sequential inference stopping testing null"
    };
    const freq=new Map(),hits=[];
    for(const [key,title] of Object.entries(index.papers)){
      const match=[...new Set(tokens(title))].filter(t=>weights.has(t));
      const hints=tokens(tags[key]||"").filter(t=>weights.has(t)&&!match.includes(t));
      for(const t of [...match,...hints])freq.set(t,(freq.get(t)||0)+1);
      if(match.length+hints.length)hits.push({key,match,hints});
    }
    const score=t=>Math.min(weights.get(t),8)*Math.log(1+10000/Math.max(10,freq.get(t)));
    for(const h of hits){
      h.match.sort((a,b)=>score(b)-score(a));
      const relevant=[...h.match,...h.hints];
      h.score=relevant.reduce((s,t)=>s+score(t),0)*Math.min(3,relevant.length);
    }
    return hits.sort((a,b)=>b.score-a.score||a.key.localeCompare(b.key));
  }
  function show({$,element:e,button,sheet,close,call,current,entry,changed,draw,info,controls}){
    const book=current(),root=e("section","","venue-browser");
    const selected=new Set(),ranked=Object.keys(index.papers);
    const source=(id,label)=>button(label,()=>call("conferenceSource",{key:id}),"quiet");
    const search=e("input");search.type="search";search.placeholder="Search conferences or paper titles";search.setAttribute("aria-label",search.placeholder);
    const filter=e("select");filter.setAttribute("aria-label","Show");
    for(const label of ["Upcoming deadlines","Related to this notebook","2026 papers","Past entry dates"])filter.add(new Option(label,label));
    const tools=e("div","","venue-tools"),results=e("div","","venue-results"),msg=e("p"),footer=e("div");
    msg.setAttribute("role","status");tools.append(search,filter);
    let limit=12,scope="",matches;
    function examples(id){
      return Object.keys(lessons).filter(k=>k.startsWith(id+"/"));
    }
    function paper(key){
      const box=e("article","","venue-paper"),label=e("label"),pick=e("input");
      pick.type="checkbox";pick.checked=selected.has(key);
      pick.onchange=()=>{if(pick.checked)selected.add(key);else selected.delete(key);update()};
      label.append(pick,e("span",index.papers[key]));box.append(label);
      if(lessons[key])box.append(e("p",lessons[key]));
      box.append(source(key,key.split("/")[0].toUpperCase()+" 2026 ↗"));
      return box;
    }
    const save=button("Save reading list",async()=>{
      if(!selected.size||current()!==book)return;
      const ids=[...new Set([...selected].map(k=>k.split("/")[0]))];
      const body=["## Conference study · 2026 proceedings","Published examples only. Verify novelty against additional prior work. Selection does not explain acceptance."];
      for(const id of ids){
        const row=featured.find(x=>x[0]===id);
        body.push("### "+id.toUpperCase()+" 2027",
          (row[2]?"Abstract 2027-"+row[2]+" · ":"")+(id==="acl"?"ARR submission":"Paper")+" 2027-"+row[3]+" AoE. Verify dates before submitting.",row[5]);
        for(const key of selected)if(key.startsWith(id+"/")){
          const code=key.split("/")[1];
          const url=id==="acl"?"https://aclanthology.org/2026.acl-long."+code+"/":id==="ijcai"?"https://ijcai.org/proceedings/2026/"+code:"https://proceedings.mlr.press/"+(id==="colt"?"v336":"v306")+"/"+code+".html";
          body.push(index.papers[key]+"\n"+url+"\n"+(lessons[key]||"Read the paper and identify its closest claim, comparator and evidence."));
        }
      }
      body.push("### Revision assignment","For each source, distinguish shared ideas from our narrowest new claim. Identify a falsification test and rewrite the opening around one measured result. Flag missing evidence. Cite sources and use original prose.");
      save.disabled=true;book.messages.push(entry("note",body.join("\n\n")));
      const ok=await changed(book);draw();close();if(ok)info("Study note saved to "+book.title);
    },"primary");
    function update(){save.disabled=!selected.size||selected.size>10;save.textContent=selected.size>10?"Choose at most 10":"Save study note"+(selected.size?" · "+selected.size:"")}
    function display(){
      results.replaceChildren();footer.replaceChildren();
      const query=words(search.value),match=s=>query.every(t=>s.toLowerCase().includes(t));
      if(filter.value==="Related to this notebook"){
        matches ||= related(book);
        const hits=matches.filter(h=>match(h.key.split("/")[0]+" "+index.papers[h.key]));
        msg.textContent=hits.length?"Title and topic matches · Ranked locally using the notebook title and up to six recent saved questions or notes.":"No title matches. Try a shorter search in 2026 papers.";
        for(const h of hits.slice(0,limit)){
          const card=paper(h.key);
          if(h.match.length)card.append(e("small","Shared words · "+h.match.slice(0,5).join(", ")));
          if(h.hints.length)card.append(e("p","Curated topics · "+h.hints.slice(0,5).join(", ")));
          results.append(card);
        }
        if(hits.length>limit)results.append(button("Show more",()=>{limit+=20;display()}));
        return;
      }
      const papers=filter.value==="2026 papers";
      const now=Date.now();
      const more=count=>{if(count>limit)results.append(button("Show more",()=>{limit+=20;display()}))};
      if(papers){
        const keys=ranked.filter(k=>(!scope||k.startsWith(scope+"/"))&&match(k.split("/")[0]+" "+index.papers[k])).sort((a,b)=>Number(!!lessons[b])-Number(!!lessons[a]));
        msg.textContent=keys.length.toLocaleString()+" published titles · "+(scope?scope.toUpperCase():"4 venues")+" · 2026. Select examples to study.";
        if(scope)results.append(button("All venues",()=>{scope="";display()}));
        for(const key of keys.slice(0,limit))results.append(paper(key));
        more(keys.length);return;
      }
      const list=featured.map(([id,topic,a,b,stats,focus])=>{
        const dates=[a,b].filter(Boolean).map(x=>"2027-"+x);
        const at=x=>instant(x+" 23:59:59","AoE");
        return {id,name:id.toUpperCase()+" 2027",topic,stats,focus,dates,start:a?at(dates[0]):null,end:at(dates.at(-1)),zone:"AoE"};
      }).concat(calendar).filter(x=>match(x.name+" "+x.topic+" "+(x.focus||""))&&((x.start||x.end)>=now)===(filter.selectedIndex===0));
      msg.textContent=list.length+" calls · Official picks first · "+(refreshed?"Community calendar refreshed":"Snapshot "+index.asOf);
      for(const x of list.slice(0,limit)){
        const card=e("article","","venue-card"),head=e("div","","venue-head");
        head.append(e("h3",x.name),e("small",x.id?"Official dates":"Community · verify"));
        card.append(head,e("p",x.topic));
        const stage=x.id==="acl"?"ARR submission":"Paper";
        const dates=x.dates.map((day,i)=>(x.start&&i===0?"Abstract":stage)+" "+day).join("  ·  ");
        card.append(e("strong",dates+" · "+x.zone),e("p",(x.start?"Abstract":"Submission")+" cutoff locally · "+new Date(x.start||x.end).toLocaleString()));
        if(x.note)card.append(e("p",x.note));
        if(x.id){
          const view=e("details"),keys=examples(x.id);
          view.append(e("summary","Study "+keys.length+" published examples from 2026"));
          if(x.stats)view.append(e("p",x.stats),source(x.id+"-stats","Official figures ↗"));
          else view.append(e("p","No verified acceptance rate in this snapshot."));
          view.append(e("p",x.focus));
          view.append(button("Select these examples",()=>{
            if(new Set([...selected,...keys]).size>10)throw Error("Select up to 10 examples.");
            keys.forEach(k=>selected.add(k));
            view.querySelectorAll("input").forEach(input=>input.checked=true);
            update();
          }));
          keys.forEach(k=>view.append(paper(k)));
          view.append(button("Browse "+x.id.toUpperCase()+" titles",()=>{scope=x.id;filter.value="2026 papers";search.value="";limit=12;display();search.focus()}));
          card.append(view,source(x.id,"Official call & dates ↗"));
        }else card.append(source("calendar","Check CCFDDL ↗"));
        results.append(card);
      }
      more(list.length);
      const refresh=button("Refresh calendar",async()=>{
        refresh.disabled=true;refresh.textContent="Checking CCFDDL…";
        try{
          const rows=community(JSON.parse((await call("conferenceCalendar")).catalog));
          if(!rows.length)throw Error();
          calendar=rows;refreshed=true;display();
        }catch{refresh.disabled=false;refresh.textContent="Retry refresh";msg.textContent="Refresh unavailable. Previous dates retained."}
      });
      footer.append(refresh,e("small","Fetches the public CCFDDL calendar only. Search stays local. Official picks and paper titles are bundled. AoE is UTC−12."));
    }
    calendar ||= community(index.calendar);
    sheet("Conferences");$("fields").append(root);
    root.append(tools,msg,results,footer);
    const reset=()=>{limit=12;scope="";display()};
    search.oninput=()=>{limit=12;display()};filter.onchange=reset;
    controls(e("small","Published papers only · Acceptance reasons are unknown."),button("Clear picks",()=>{
      selected.clear();root.querySelectorAll("input[type=checkbox]").forEach(box=>box.checked=false);update();
    },"quiet"),save);
    update();display();search.focus();
  }
  return {show,instant,community,related};
})();
