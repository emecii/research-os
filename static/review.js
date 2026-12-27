"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const main = document.querySelector("main");
  const date = value => new Date(value).toLocaleString();
  let token = location.hash.slice(1), timer, busy = false, until = 0;
  history.replaceState(null, "", location.pathname);
  window.addEventListener("hashchange",()=>{ end("Opening snapshot…"); location.reload(); });
  const invalid = "This link is missing, expired or closed. Ask the researcher for a new review link.";
  function end(message) {
    token = "";
    clearTimeout(timer);
    main.hidden = $("close").hidden = true;
    main.replaceChildren();
    $("notice").hidden = false;
    $("notice").textContent = message;
  }
  $("close").onclick = () => end("Review closed. Reopen the original link to return.");
  window.addEventListener("pagehide", () => end("Reopen the original link to return."));
  async function load(text) {
    if (!token || busy) return;
    busy = true;
    $("send").disabled = true;
    if (text) $("text").readOnly = true;
    try {
      const headers = {Authorization:"Bearer "+token};
      if (text) headers["Content-Type"] = "application/json";
      const r = await fetch("/api/review",{headers,method:text?"POST":"GET",
        body:text?JSON.stringify({text}):undefined,credentials:"omit",redirect:"error",cache:"no-store"});
      if (!token) return;
      if ([401,403,404].includes(r.status)) return end(invalid);
      const data = await r.json();
      if (!token) return;
      if (!r.ok) {
        if (text && [400,409,429].includes(r.status)) {
          $("status").textContent = data.error || "Review could not be posted.";
          return;
        }
        throw Error();
      }
      if (main.hidden) {
        until = Date.parse(data.expires_at);
        timer = setTimeout(()=>end(invalid),Math.max(0,until-Date.now()));
        document.querySelector("h1").textContent = data.title;
        $("posted").textContent = "Research snapshot · "+date(data.created_at);
        $("result").replaceChildren(renderResearchText(data.text));
        $("expiry").textContent = "Anyone with this link can read this snapshot and its comments until "+date(data.expires_at)+". Keep the link private.";
        main.hidden = $("close").hidden = false;
        $("notice").hidden = true;
      }
      $("count").textContent = "Comments · "+data.comments.length;
      $("thread").replaceChildren(...data.comments.slice().reverse().map(c=>{
        const row=document.createElement("section"), label=document.createElement("small");
        label.textContent="Guest · "+date(c.at);
        row.dir="auto";
        row.append(label,document.createTextNode(c.text));
        return row;
      }));
      if (text) {
        $("text").value = "";
        $("status").textContent = "Posted for the researcher to review.";
      }
    } catch {
      if (!token) return;
      if (main.hidden) $("notice").textContent = "Connection failed. Reopen the original link to try again.";
      else if (text) $("status").textContent = "Delivery unconfirmed. Check the thread before retrying.";
    } finally {
      busy=false;
      if (token) { $("send").disabled=false; $("text").readOnly=false; }
    }
  }
  document.querySelector("form").onsubmit=e=>{
    e.preventDefault();
    const value=$("text").value.trim();
    if (value) load(value);
    else $("status").textContent="Write a comment before posting.";
  };
  if (!/^ros_review_[A-Za-z0-9_-]{43}$/.test(token)) return end(invalid);
  load();
  document.addEventListener("visibilitychange",()=>{ if (token&&!document.hidden) load(); });
  setInterval(()=>{ if (token&&!document.hidden) load(); },60000);
})();
