"use strict";
// Keep model content inert. No embedded resources, HTML or executable URLs.
const renderResearchText = (() => {
  const md = window
    .markdownit({ html: false, linkify: false, breaks: true, maxNesting: 24 })
    .disable(["image", "autolink", "link", "reference"]);
  md.inline.ruler.before("escape", "math", (state, silent) => {
    const pos = state.pos;
    for (const [start, end] of [
      ["\\(", "\\)"],
      ["\\[", "\\]"],
      ["$$", "$$"],
      ["$", "$"],
    ]) {
      if (!state.src.startsWith(start, pos)) continue;
      const first = pos + start.length;
      const stop = state.src.indexOf(end, first);
      if (stop <= first || stop - first > 4096 || stop >= state.posMax)
        return false;
      if (
        start === "$" &&
        (/\s/.test(state.src[first]) || /\s/.test(state.src[stop - 1]))
      )
        return false;
      if (!silent) {
        const token = state.push("math", "math", 0);
        token.content = state.src.slice(first, stop);
        token.block = start === "$$" || start === "\\[";
      }
      state.pos = stop + end.length;
      return true;
    }
    return false;
  });
  md.renderer.rules.math = (tokens, i) => {
    const token = tokens[i];
    try {
      return window.katex.renderToString(token.content, {
        output: "mathml",
        displayMode: token.block,
        trust: false,
        strict: "error",
        maxExpand: 250,
        maxSize: 12,
      });
    } catch {
      return md.utils.escapeHtml(token.content);
    }
  };
  return (text) => {
    const node = document.createElement("div");
    node.className = "research-text";
    try {
      node.innerHTML = md.render(String(text));
    } catch {
      node.textContent = text;
    }
    return node;
  };
})();
