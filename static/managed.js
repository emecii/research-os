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
    const query = new URLSearchParams(location.search);
    const fragment = new URLSearchParams(location.hash.slice(1));
    let callback = query.has("code") ? query.get("code") :
      query.has("error") || fragment.has("error") || fragment.has("access_token") ? "" : null;
    if (callback !== null) {
      history.replaceState(null,"",location.pathname);
      query.delete("code");
    }
    const validCode = value => typeof value === "string" && /^[A-Za-z0-9._~-]{8,2048}$/.test(value);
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
    const magic = config.magicLink === true;
    const destination = location.origin + location.pathname;
    const pendingKey = "ros-pkce:" + destination;
    const channel = magic && window.BroadcastChannel ? new BroadcastChannel(pendingKey) : null;
    let cancelRelay = () => {};
    const removePending = () => {
      try { sessionStorage.removeItem(pendingKey); } catch { /* Storage blocked. */ }
    };
    const encode = bytes => btoa(String.fromCharCode(...bytes))
      .replaceAll("+","-").replaceAll("/","_").replaceAll("=","");
    const random = () => encode(crypto.getRandomValues(new Uint8Array(32)));
    const valid = value => typeof value === "string" && /^[A-Za-z0-9_-]{43}$/.test(value);
    const expired = "This link has expired or was already used. Request a new sign-in link.";
    let verifying = false, generation = 0, timer, checking = false;
    function pending() {
      try {
        const state = JSON.parse(sessionStorage.getItem(pendingKey));
        if (state?.destination === destination && state.origin === origin && valid(state.verifier) &&
            valid(state.id) && state.until > Date.now() && state.until <= Date.now()+900000) return state;
      } catch { /* Corrupt or unavailable storage never authorizes sign-in. */ }
      return null;
    }
    function step(verify) {
      verifying = verify;
      code.value = hint.textContent = "";
      hint.classList.remove("failed");
      email.readOnly = verify;
      email.parentElement.hidden = magic && verify;
      code.required = verify && !magic;
      change.hidden = !verify;
      $("code-field").hidden = !verify || magic;
      submit.hidden = magic && verify;
      submit.textContent = magic ? "Email me a sign-in link" : verify ? "Verify and sign in" : "Email me a code";
      change.textContent = magic ? "Request a new link" : "Change email or request a new code";
      if (verify) hint.textContent = magic ?
        "Check your invited email. Keep this tab open and open the link in this browser." :
        "Check your invited email for a one-time code.";
    }
    function clear() {
      cancelRelay();
      generation++;
      clearTimeout(timer);
      if (magic) removePending();
      email.value = "";
      step(false);
    }
    function fail(message) {
      hint.classList.add("failed");
      hint.textContent = message;
    }
    function waitForLink(state) {
      step(true);
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (!checking) { clear(); fail(expired); }
      }, state.until-Date.now());
    }
    // A new invitation (or rotated membership) requires a one-time proof of
    // possession. Never include a personal credential in provider requests.
    let cancelActivation;
    function activate(access) {
      return new Promise((resolve,reject) => {
        const input = document.createElement("input");
        Object.assign(input,{id:"activation-token",type:"password",required:true,maxLength:128});
        input.autocomplete = "off";
        const label = document.createElement("label");
        label.append("Personal lab token",input);
        const activate = document.createElement("button"), cancel = document.createElement("button");
        Object.assign(activate,{id:"activation-submit",type:"submit",className:"primary",textContent:"Activate email sign-in"});
        Object.assign(cancel,{id:"activation-cancel",type:"button",textContent:"Cancel"});
        const previous = form.onsubmit;
        const hidden = [...$("welcome").querySelectorAll("form:not(#email-login),#google,.email-divider,#email-change,#email-submit,#code-field")].filter(el=>!el.hidden);
        for (const el of hidden) el.hidden = true;
        hint.textContent = "Confirm your lab membership once. Your token is sent only to Research OS.";
        submit.before(label,activate,cancel);
        input.focus();
        let finished = false;
        const timeout = setTimeout(() => finish(null,Error("expired")),300000);
        function finish(result,error) {
          if (finished) return;
          finished = true;
          clearTimeout(timeout);
          cancelActivation = null;
          input.value = "";
          label.remove();
          activate.remove();
          cancel.remove();
          for (const el of hidden) el.hidden = false;
          form.onsubmit = previous;
          if (error) reject(error);
          else resolve(result);
        }
        cancelActivation = () => finish(null);
        cancel.onclick = cancelActivation;
        form.onsubmit = async event => {
          event.preventDefault();
          if (finished || activate.disabled) return;
          const credential = input.value.trim();
          input.value = "";
          if (!/^ros_[A-Za-z0-9_-]{43}$/.test(credential)) {
            fail("Enter the personal token from your lab invitation.");
            input.focus();
            return;
          }
          input.disabled = activate.disabled = cancel.disabled = true;
          hint.classList.remove("failed");
          hint.textContent = "Confirming membership…";
          try {
            const result = await exchange(access,credential);
            if (finished) { await revoke(result.token).catch(()=>{}); return; }
            finish(result);
          } catch (err) {
            if (finished) return;
            if (err.status !== 403 && err.status !== 428) return finish(null,err);
            input.disabled = activate.disabled = cancel.disabled = false;
            fail("This token does not match the invitation. Check your current personal lab token.");
            input.focus();
          }
        };
      });
    }
    async function exchange(access, credential) {
      const res = await fetch("/api/managed/exchange",{
        method:"POST", cache:"no-store", credentials:"omit", redirect:"error", referrerPolicy:"no-referrer",
        headers:{"Content-Type":"application/json",...(credential?{Authorization:"Bearer "+credential}:{})},
        body:JSON.stringify({access_token:access})
      });
      if (!res.ok) throw Object.assign(Error(),{status:res.status});
      return res.json();
    }
    async function attempt(authCode, state, onActivation) {
      if (checking || submit.disabled) return false;
      checking = true;
      const version = generation;
      const address = email.value.trim(), otp = code.value.trim();
      code.value = "";
      const disabled = [...$("welcome").querySelectorAll("input:enabled,button:enabled")];
      for (const el of disabled) el.disabled = true;
      hint.classList.remove("failed");
      hint.textContent = verifying ? "Signing in…" : magic ? "Requesting a link…" : "Requesting a code…";
      let exchanging = false;
      try {
        if (!verifying) {
          cancelRelay();
          const payload = {email:address,create_user:false};
          let url = origin+"/auth/v1/otp";
          if (magic) {
            state = {id:random(), verifier:random(), origin, destination, until:Date.now()+900000};
            const hash = await crypto.subtle.digest("SHA-256",new TextEncoder().encode(state.verifier));
            payload.code_challenge = encode(new Uint8Array(hash));
            payload.code_challenge_method = "s256";
            url += "?redirect_to=" + encodeURIComponent(destination);
            sessionStorage.setItem(pendingKey,JSON.stringify(state));
          }
          await send(url,payload,config.publishableKey);
          if (version === generation) magic ? waitForLink(state) : step(true);
          return;
        }
        if (magic) {
          if (!authCode || !state || state.id !== pending()?.id) throw Error();
          clearTimeout(timer);
          sessionStorage.removeItem(pendingKey);
        }
        const provider = magic ?
          await send(origin+"/auth/v1/token?grant_type=pkce",
            {auth_code:authCode,code_verifier:state.verifier},config.publishableKey) :
          await send(origin+"/auth/v1/verify",{type:"email",email:address,token:otp},config.publishableKey);
        if (version !== generation) return false;
        if (!provider.access_token) throw Error();
        exchanging = true;
        let result;
        try { result = await exchange(provider.access_token); }
        catch (err) {
          if (err.status !== 428 || version !== generation) throw err;
          onActivation?.();
          result = await activate(provider.access_token);
          if (!result) { clear(); return false; }
        }
        if (!/^ros_studio_[A-Za-z0-9_-]{43}$/.test(result.token)) throw Error();
        if (version !== generation) { await revoke(result.token); return false; }
        await consume(result.token);
        clear();
        return $("welcome").hidden;
      } catch (err) {
        if (version !== generation) return false;
        const wasVerifying = verifying;
        if (magic || exchanging) clear();
        fail(err.status === 429 ? "Too many attempts. Wait before trying again." :
          exchanging ? "Could not open this lab. Check your invitation or use your personal lab code." :
          magic ? wasVerifying ? expired : "Could not send a link. Check your invitation or try again later." :
          verifying ? "Could not verify the code. Try again or request a new code." :
          "Could not send a code. Check your invitation or try again later.");
        return false;
      } finally {
        checking = false;
        for (const el of disabled) el.disabled = false;
        if (version === generation && verifying && !magic) code.focus();
      }
    }
    change.onclick = () => { const address = email.value; clear(); email.value = address; email.focus(); };
    form.onsubmit = event => {
      event.preventDefault();
      if (!magic || !verifying) attempt();
    };
    window.addEventListener("pagehide", () => {
      generation++;
      cancelActivation?.();
      cancelRelay();
      code.value = email.value = "";
      clearTimeout(timer);
      channel?.close();
    });
    if (magic) window.addEventListener("pageshow", e => { if (e.persisted) location.reload(); });
    form.hidden = false;
    step(false);
    if (!magic) return clear;

    // Only a tab waiting for a link to this exact page can redeem it. Neither
    // the PKCE verifier nor the resulting access credential crosses tabs.
    const state = pending();
    if (state) waitForLink(state);
    else removePending();
    if (channel) channel.onmessage = async ({data}) => {
      const waiting = pending();
      if (!waiting || !verifying || checking || data?.destination !== destination || !valid(data.request)) return;
      const reply = {destination,request:data.request,id:waiting.id};
      if (data.kind === "offer") channel.postMessage({...reply,kind:"ready"});
      if (data.kind === "deliver" && data.id === waiting.id && validCode(data.code)) {
        const ok = await attempt(data.code,waiting,() => channel.postMessage({...reply,kind:"activate"}));
        try { channel.postMessage({...reply,kind:ok?"success":"failed"}); } catch { /* Tab closed. */ }
      }
    };
    if (callback !== null) {
      if (!validCode(callback)) { clear(); fail(expired); }
      else if (state) { const code = callback; callback = null; await attempt(code,state); }
      else if (!channel) fail("Open your link in the tab where you requested it.");
      else {
        // Wait for a live recipient before sending a one-use code. A fresh
        // request ID prevents a delayed reply from confirming another link.
        const request = random();
        let target = "";
        const timeout = setTimeout(() => {
          cancelRelay();
          fail("Open the link in the same browser with the original tab still open, or request a new link.");
        },15000);
        hint.textContent = "Connecting to the tab where you started sign-in…";
        const receive = ({data}) => {
          if (data?.destination !== destination || data.request !== request || !valid(data.id)) return;
          if (data.kind === "ready" && !target) {
            target = data.id;
            channel.postMessage({kind:"deliver",destination,request,id:target,code:callback});
            callback = null;
          } else if (target === data.id && data.kind==="activate") {
            clearTimeout(timeout);
            hint.textContent = "Return to your original Research OS tab to confirm your membership. You can close this tab.";
          } else if (target === data.id && ["success","failed"].includes(data.kind)) {
            cancelRelay();
            if (data.kind === "success") hint.textContent = "Signed in. Return to your original Research OS tab. You can close this tab.";
            else fail("Sign-in failed. Return to your original tab to request another link.");
          }
        };
        cancelRelay = () => {
          callback = null;
          clearTimeout(timeout);
          channel.removeEventListener("message",receive);
        };
        channel.addEventListener("message",receive);
        channel.postMessage({kind:"offer",destination,request});
      }
    }
    return clear;
  }
  return {setup,revoke};
})();
