"use strict";
(() => {
  const code = new URLSearchParams(location.search).get("code");
  history.replaceState(null, "", location.pathname);
  const get = id => document.getElementById(id);
  if (!/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(code || "")) {
    get("message").textContent = "This link is missing or expired. Request a new sign-in email in Studio.";
    return;
  }
  get("message").textContent = "";
  get("return").hidden = false;
  get("open").href = "researchos-studio://signin?code=" + encodeURIComponent(code);
  get("code").value = code;
  get("copy").onclick = async () => {
    try { await navigator.clipboard.writeText(code); get("copy").textContent = "Copied"; }
    catch { get("code").select(); }
  };
  addEventListener("pagehide", () => {
    get("code").value = "";
    get("open").removeAttribute("href");
    get("return").hidden = true;
    get("message").textContent = "Request a new email in Studio to sign in again.";
  });
})();
