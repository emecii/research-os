"use strict";
// Surface selection is presentation only. All API permissions are enforced by
// the server. A web URL, including a legacy session link, cannot opt into Studio.
(() => {
  window.researchStudio = typeof window.webkit?.messageHandlers?.researchOS?.postMessage === "function";
  const loopback = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
  if (!loopback && !window.researchStudio) {
    const query = new URLSearchParams(location.search);
    if (query.has("state") && (query.has("code") || query.has("error"))) {
      history.replaceState(null, "", "/");
      sessionStorage.setItem("ros-google-callback", JSON.stringify({
        state:query.get("state"), code:query.get("code"), error:query.has("error")
      }));
    }
    location.replace("/dashboard.html");
    return;
  }
  const assets = document.querySelector("#studio-assets").content;
  const fail = () => {
    document.body.textContent = "Could not load Research OS. Check your connection and reload.";
    document.body.hidden = false;
  };
  const pending = [];
  for (const asset of assets.children) {
    const node = document.createElement(asset.localName);
    if (asset.localName === "script") {
      node.async = false;
      node.src = asset.getAttribute("src");
    } else {
      node.rel = "stylesheet";
      node.href = asset.getAttribute("href");
    }
    pending.push(new Promise((resolve, reject) => {
      node.onload = resolve;
      node.onerror = reject;
    }));
    document.head.append(node);
  }
  Promise.all(pending).then(() => { document.body.hidden = false; }, fail);
})();
