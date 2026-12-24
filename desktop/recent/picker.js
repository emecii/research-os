"use strict";
const $ = id => document.getElementById(id);
const ask = (action, data = {}) => window.webkit.messageHandlers.localHistory.postMessage({action,...data});
const name = entry => entry.provider === "claude" ? "Claude Code" : "Codex";
const element = (tag,text) => {
  const e = document.createElement(tag);
  e.textContent = text;
  return e;
};
let local = false, sessions = [], active = null, turns = [], loading = false;
const selection = () => turns.filter(t => t.selected);
function update() {
  const items = selection();
  const length = items.reduce((n,t) => n+t.text.length,0);
  const bad = items.length>79 || length>120000 || items.some(t=>!t.text.trim() || t.text.length>64000);
  $("status").textContent = bad ? "Choose up to 79 nonempty messages, 64,000 characters each and 120,000 total." :
    items.length+" of "+turns.length+" selected · "+length.toLocaleString()+" characters";
  $("continue").disabled = bad || !items.length;
}
function render() {
  const main = $("results");
  main.replaceChildren();
  const q = $("search").value.trim().toLocaleLowerCase();
  const contains = value => value.toLocaleLowerCase().includes(q);
  if (!active) {
    const entries = sessions.filter(s => (!$("source").value || $("source").value === s.provider) &&
      contains([s.title,s.project,name(s),s.sessionId].join(" ")));
    $("status").textContent = entries.length+" conversations on this Mac";
    for (const s of entries) {
      const row = element("button","");
      row.className = "session";
      const time = new Date(s.timestamp);
      const sameDay = time.toDateString() === new Date().toDateString();
      const when = time.toLocaleString(undefined, {dateStyle:sameDay?undefined:"medium",timeStyle:"short"});
      row.append(element("strong",s.title),element("span",[name(s),s.project].filter(Boolean).join(" · ")),
        element("time",when));
      row.onclick = () => openSession(s,local);
      if (local) {
        const pair = element("div","");
        pair.className = "choice";
        const manual = element("button","Choose messages");
        manual.className = "manual";
        manual.setAttribute("aria-label","Choose messages from "+s.title);
        manual.onclick = () => openSession(s,false);
        row.setAttribute("aria-label","Continue "+s.title);
        row.append(element("b","Continue →"));
        pair.append(row,manual);
        main.append(pair);
      } else main.append(row);
    }
  } else {
    turns.forEach((t,i) => {
      if (!contains(t.text)) return;
      const row = element("article",""), label = element("label","");
      const box = document.createElement("input"), text = document.createElement("textarea");
      box.type = "checkbox";
      box.checked = !!t.selected;
      box.onchange = () => { t.selected = box.checked; update(); };
      label.append(box,element("span",(i+1)+" · "+(t.role==="user"?"You":name(active))));
      text.spellcheck = false;
      text.value = t.text;
      text.setAttribute("aria-label","Message "+(i+1));
      text.oninput = () => { t.text = text.value; update(); };
      row.append(label,text);
      main.append(row);
    });
    update();
  }
  if (!main.children.length) main.append(element("p",sessions.length ?
    "No matches. Try another search." : "No local chats found in the default Codex or Claude Code folders. You can still browse for a file."));
  main.scrollTop = 0;
}
function changeView(s) {
  active = s;
  const browsing = !s;
  $("library").hidden = $("source").hidden = !browsing;
  $("continue").textContent = local ? "Open notebook" : "Continue to setup";
  $("review").hidden = $("back").hidden = browsing;
  document.querySelector("h1").textContent = s ? s.title : "Recent research";
  $("note").textContent = s ? name(s) + (local ? " · Customize the context to keep on this Mac." : " · Only checked messages will enter the shared lab page.") :
    local ? "Choose a conversation to pick up where you left off. Studio prepares a short recap on this Mac." :
      "Choose what to send to the shared lab. You can review it first.";
  $("search").value = browsing ? priorQuery : "";
  $("search").placeholder = browsing ? "Search conversations or session IDs" : "Search all messages";
  $("search").setAttribute("aria-label",$("search").placeholder);
  render();
  if (s) $("results").scrollTop = $("results").scrollHeight;
  $("search").focus();
}
let priorQuery = "";
async function openSession(entry,quick) {
  if (loading) return;
  loading = true;
  $("status").textContent = "Reading on this Mac…";
  try {
    const log = readSessionLog(await ask("read",{index:entry.index}));
    if (log.provider !== entry.provider) throw Error("Unexpected conversation format.");
    if (quick) {
      if (entry.sessionId && log.sessionId && log.sessionId.toLowerCase() !== entry.sessionId)
        throw Error("Session ID changed. Reopen the picker.");
      await ask("quick",{index:entry.index,brief:continuationBrief(log)});
      return;
    }
    priorQuery = $("search").value;
    turns = log.messages;
    $("title").value = "Research from " + name(entry);
    $("goal").value = "";
    $("resume").hidden = !entry.canResume;
    changeView(entry);
  } catch (e) { $("status").textContent = e.message; }
  finally { loading = false; }
}
$("source").onchange = $("search").oninput = render;
$("browse").onclick = () => ask("browse");
$("cancel").onclick = () => ask("cancel");
$("back").onclick = () => { turns=[]; changeView(null); };
document.onkeydown = e => {
  if (e.key === "Escape") {e.preventDefault(); active ? $("back").click() : $("cancel").click();}
};
$("recent").onclick = () => {
  turns.slice(-6).forEach(t => t.selected = true);
  $("search").value = "";
  render();
  $("results").scrollTop = $("results").scrollHeight;
};
$("clear").onclick = () => {turns.forEach(t => t.selected = false);render();};
$("mask").onclick = () => {
  selection().forEach(t => {t.text = t.text.replace(/\/(?:Users|Volumes|home|private\/var|var\/folders)\/[^\s)\]>"`]+/g,"[local path]");});
  render();
};
$("resume").onclick = async () => {
  await ask("copy",{index:active.index});
  $("status").textContent = "Copied. Run in Terminal in the original project folder to resume there.";
};
const prompts = {
  evidence:"Review the selected conversation. Separate supported findings from assumptions, flag missing evidence, and propose one decisive check.",
  tasks:"Propose numbered Markdown headings (## Task 1, ## Task 2, …) for independent tasks with dependencies, inputs, deliverables and success criteria. Flag missing files.",
  test:"Design a reproducible CPU experiment for the most important unresolved question. Include a baseline, fixed seed, metric, failure criterion and budget. Wait for approval to run."
};
$("continue").onclick = async () => {
  if (!active || $("continue").disabled) return;
  const messages = selection().map(({text,role}) => ({text,role}));
  await ask("continue",{selection:{provider:active.provider,messages,title:$("title").value.trim(),question:prompts[$("goal").value]||""}});
};
ask("list").then(({entries,local:onDevice})=>{
  local = onDevice;
  sessions=entries.map((r,index)=>({...r,index}));
  changeView(null);
}).catch(e=>{$("status").textContent=e.message;});
