(() => {
  if (location.origin !== "https://107.170.16.15" || location.pathname !== "/") return;
  function install() {
    const original = window.chooseSessionLog;
    if (typeof original !== "function") return;
    window.chooseSessionLog = async (dialog, next) => {
      let selected;
      try {
        selected = await window.webkit.messageHandlers.researchOS.postMessage({action:"recent"});
      } catch {
        return original(dialog,next);
      }
      if (!selected) return;
      if (selected.browse) return original(dialog,next);
      const {provider,messages,title,question} = selected;
      next({provider,messages},title,question);
    };
    const update = () => {
      const control = document.querySelector('[data-rs-action="bring"]');
      if (control && control.textContent !== "Continue existing research")
        control.textContent = "Continue existing research";
    };
    new MutationObserver(update).observe(document.body,{subtree:true,childList:true});
    update();
  }
  if (document.readyState === "complete") install();
  else window.addEventListener("load",install,{once:true});
})();
