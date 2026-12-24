"use strict";
(() => {
  const get = id => document.getElementById(id);
  const key = "ros-dashboard";
  const pending = "ros-google-start";
  const callback = "ros-google-callback";
  const store = sessionStorage;
  let token = store.getItem(key) || "";
  let busy = false, prior = "", generation = 0;
  const error = e => get("login-error").textContent = e.message;
  async function request(path, body, credential = "") {
    const headers = {};
    if (credential) headers.Authorization = "Bearer " + credential;
    if (body) headers["Content-Type"] = "application/json";
    const res = await fetch("/api/" + path, {method:body ? "POST":"GET", cache:"no-store",
      redirect:"error", headers, body:body ? JSON.stringify(body) : undefined});
    if (res.status >= 500) throw Error("The lab server is unavailable. Try again shortly.");
    const data = await res.json();
    if (!res.ok) throw Object.assign(Error(data.error || "Unable to sign in."), {status:res.status});
    return data;
  }
  function showLogin() {
    generation++;
    token = prior = "";
    store.removeItem(key);
    get("results").replaceChildren();
    get("identity").textContent = "";
    get("lab").textContent = "Dashboard";
    for (const name of ["web-status","logout","results","identity","retry"]) get(name).hidden = true;
    get("welcome").hidden = false;
    get("install").close();
    request("auth/google").then(r => get("google").hidden = !r.enabled).catch(() => {});
  }
  async function update() {
    if (!token || busy) return;
    busy = true;
    const version = generation;
    try {
      const data = await request("dashboard", null, token);
      if (version !== generation) return;
      const raw = JSON.stringify(data);
      if (prior !== raw) {
        window.cloudDashboard.mount(get("results"), data, {onMac:() => get("install").showModal()});
        prior = raw;
      }
      get("lab").textContent = data.project;
      get("identity").textContent = data.name;
      for (const name of ["identity","logout","results"]) get(name).hidden = false;
      for (const name of ["web-status","welcome","retry"]) get(name).hidden = true;
    } catch (e) {
      if (version !== generation) return;
      if (e.status === 401 || e.status === 403) {
        showLogin();
        error(e);
      } else {
        get("web-status").textContent = prior ? "Showing saved results. Refresh failed." : "Could not load results.";
        get("web-status").hidden = get("retry").hidden = false;
        get("logout").hidden = false;
      }
    } finally {busy = false;}
  }
  async function enter(response) {
    token = response.token;
    store.setItem(key, token);
    emailLogin.then(clear => clear?.());
    get("token").value = "";
    get("login-error").textContent = "";
    await update();
  }
  const emailLogin = window.labEmail.setup(async credential => {
    // Exchange the temporary write credential for a read-only dashboard session.
    let session;
    try { session = await request("dashboard/login", {}, credential); }
    finally { await window.labEmail.revoke(credential).catch(() => error(Error("Temporary session revocation was not confirmed."))); }
    await enter(session);
  });
  get("login").onsubmit = async e => {
    e.preventDefault();
    const button = e.currentTarget.querySelector("button");
    get("email-submit").disabled = button.disabled = true;
    try { await enter(await request("dashboard/login", {}, get("token").value.trim())); }
    catch (e) {error(e);}
    finally {get("email-submit").disabled = button.disabled = false;}
  };
  get("google").onclick = async () => {
    get("google").disabled = true;
    try {
      const {url,state,verifier} = await request("auth/google/start", {});
      if (new URL(url).origin !== "https://accounts.google.com") throw Error("Invalid sign-in destination.");
      store.setItem(pending, JSON.stringify({state,verifier}));
      location.assign(url);
    } catch (e) {error(e); get("google").disabled = false;}
  };
  get("logout").onclick = async () => {
    const old = token;
    showLogin();
    try {
      await request(old.startsWith("ros_web_") ? "auth/google/logout" : "dashboard/logout", {}, old);
    } catch (e) {
      if (e.status !== 401) error(Error("Signed out of this tab. Could not confirm server revocation."));
    }
  };
  get("retry").onclick = update;
  get("close").onclick = () => get("install").close();
  fetch("/mac-availability",{cache:"no-store"}).then(r=>r.json())
    .then(r=>get("download").hidden=!r.available).catch(()=>{});
  get("download").onclick = async () => {
    get("download").disabled = true;
    get("download-error").textContent = "";
    try {
      const res = await fetch("/api/mac-preview", {headers:{Authorization:"Bearer " + token},
        cache:"no-store",redirect:"error"});
      if (!res.ok || res.headers.get("Content-Type") !== "application/zip") throw Error("Download unavailable. Try signing in again.");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(await res.blob());
      a.download = "Research-OS-preview.zip";
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    } catch (e) { get("download-error").textContent = e.message; }
    finally {get("download").disabled = false;}
  };
  async function start() {
    const answer = store.getItem(callback);
    const legacy = store.getItem("research-os-token");
    store.removeItem("research-os-token");
    if (answer) {
      const challenge = store.getItem(pending);
      store.removeItem(pending);
      store.removeItem(callback);
      try {
        const reply = JSON.parse(answer), start = JSON.parse(challenge);
        if (reply.error || !start || start.state !== reply.state || !reply.code)
          throw Error("Google sign-in was cancelled or expired. Start again.");
        await enter(await request("auth/google/exchange", {...start,code:reply.code}));
      } catch (e) {showLogin(); error(e);}
    } else if (token) await update();
    else if (legacy) {
      try {await enter(await request("dashboard/login",{},legacy));}
      catch (e) {showLogin(); error(e);}
    } else showLogin();
  }
  start();
  setInterval(() => { if (!document.hidden) update(); }, 30000);
  document.addEventListener("visibilitychange", () => {if (!document.hidden) update();});
  window.addEventListener("pageshow", e => { if (e.persisted) location.reload(); });
})();
