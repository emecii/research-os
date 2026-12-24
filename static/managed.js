"use strict";
// The provider session and the write-capable lab credential never enter web storage.
window.labEmail = (() => {
  const $ = id => document.getElementById(id);
  async function revoke(token) {
    if (!/^ros_studio_[A-Za-z0-9_-]{43}$/.test(token)) return;
    const res = await fetch("/api/managed/logout", {
      method:"POST", cache:"no-store", redirect:"error", keepalive:true,
      headers:{Authorization:"Bearer " + token,"Content-Type":"application/json"}, body:"{}"
    });
    if (!res.ok && res.status !== 401) throw Error("Sign-out could not be confirmed.");
  }

  async function setup(consume) {
    const form = $("email-login");
    const email = $("lab-email"), code = $("lab-otp"), submit = $("email-submit");
    const hint = $("email-hint"), change = $("email-change");
    let config, origin;
    try {
      const response = await fetch("/api/managed", {cache:"no-store", redirect:"error"});
      if (!response.ok) return;
      config = await response.json();
      if (!config.enabled || !/^sb_publishable_[A-Za-z0-9_-]{8,256}$/.test(config.publishableKey)) return;
      const url = new URL(config.url);
      if (url.protocol !== "https:" || !/^[a-z0-9-]+\.supabase\.co$/.test(url.host) || url.username || url.password ||
          url.pathname !== "/" || url.search || url.hash) return;
      origin = url.origin;
    } catch { return; } // Token sign-in remains available during configuration failures.

    async function send(path, payload, key) {
      const res = await fetch(path, {
        method:"POST", cache:"no-store", credentials:"omit", redirect:"error", referrerPolicy:"no-referrer",
        headers:{"Content-Type":"application/json", ...(key ? {apikey:key} : {})},
        body:JSON.stringify(payload)
      });
      if (!res.ok) throw Object.assign(Error(),{status:res.status});
      return res.json();
    }
    let verifying = false, generation = 0;
    function step(verify) {
      verifying = verify;
      code.value = hint.textContent = "";
      email.readOnly = verify;
      code.required = verify;
      change.hidden = $("code-field").hidden = !verify;
      submit.textContent = verify ? "Verify and sign in" : "Email me a code";
      if (verify) hint.textContent = "Check your invited email for a one-time code.";
    }
    function clear() {
      generation++;
      email.value = "";
      step(false);
    }
    change.onclick = () => { step(false); email.focus(); };
    window.addEventListener("pagehide", clear);
    form.onsubmit = async event => {
      event.preventDefault();
      if (submit.disabled) return;
      const version = generation;
      const address = email.value.trim(), otp = code.value.trim();
      code.value = "";
      const disabled = [...$("welcome").querySelectorAll("input:enabled,button:enabled")];
      for (const el of disabled) el.disabled = true;
      hint.classList.remove("failed");
      hint.textContent = verifying ? "Checking code…" : "Requesting a code…";
      let exchanging = false;
      try {
        if (!verifying) {
          await send(origin+"/auth/v1/otp", {email:address,create_user:false}, config.publishableKey);
          if (version === generation) step(true);
          return;
        }
        const provider = await send(origin+"/auth/v1/verify",
          {type:"email", email:address, token:otp}, config.publishableKey);
        if (version !== generation) return;
        if (!provider.access_token) throw Error();
        exchanging = true;
        const result = await send("/api/managed/exchange",{access_token:provider.access_token});
        if (!/^ros_studio_[A-Za-z0-9_-]{43}$/.test(result.token)) throw Error();
        if (version !== generation) { await revoke(result.token); return; }
        await consume(result.token);
        clear();
      } catch (err) {
        if (version !== generation) return;
        if (exchanging) step(false);
        hint.classList.add("failed");
        hint.textContent = err.status === 429 ? "Too many attempts. Wait before trying again." :
          exchanging ? "Could not open this lab. Check your invitation or use your personal lab code." :
          verifying ? "Could not verify the code. Try again or request a new code." :
          "Could not send a code. Check your invitation or try again later.";
      } finally {
        for (const el of disabled) el.disabled = false;
        if (version === generation && verifying) code.focus();
      }
    };
    form.hidden = false;
    return clear;
  }
  return {setup,revoke};
})();
