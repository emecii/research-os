// Render only the bounded CPU harness's explicit difference and interval records.
window.campaignView = function (task) {
  if (task.model !== "campaign" || !task.findings) return null;
  const pattern = /^([A-Za-z0-9_-]+) \(difference of ([A-Za-z0-9_-]+), ([A-Za-z0-9_-]+)\) · mean difference=(-?\d+\.\d+), 95% percentile bootstrap interval \[(-?\d+\.\d+), (-?\d+\.\d+)\]$/gm;
  const rows = [];
  for (const match of task.findings.matchAll(pattern)) {
    const [, name, first, second, mean, low, high] = match;
    const values = [mean, low, high].map(Number);
    if (rows.length >= 8 || !values.every(v => Number.isFinite(v) && Math.abs(v) <= 1e15)
        || values[1] > values[2]) return null;
    rows.push({name, first, second, mean, low, high, values});
  }
  if (!rows.length) return null;
  const values = rows.flatMap(r => r.values);
  const min = Math.min(0, ...values), max = Math.max(0, ...values);
  const scale = x => 12 + 456 * ((Number(x) - min) / (max - min || 1));
  const card = document.createElement("figure");
  card.className = "comparison";
  const add = (parent, tag, text) => {
    const node = document.createElement(tag);
    node.textContent = text;
    parent.append(node);
    return node;
  };
  add(card, "figcaption", "Mean differences");
  add(card, "p", "Points show estimates. Lines show 95% bootstrap intervals. The dashed line marks zero.");
  for (const row of rows) {
    const item = add(card, "div", "");
    const label = add(item, "div", "");
    add(label, "strong", row.first + " − " + row.second);
    add(label, "span", row.mean + "  [" + row.low + ", " + row.high + "]");
    const svg = (parent, type, fields) => {
      const el = document.createElementNS("http://www.w3.org/2000/svg", type);
      for (const [key, value] of Object.entries(fields)) el.setAttribute(key, value);
      parent.append(el);
      return el;
    };
    const plot = svg(item, "svg", {viewBox:"0 0 480 34", "aria-hidden":"true"});
    const line = (x1, y1, x2, y2, props) => svg(plot, "line", {x1,y1,x2,y2,...props});
    line(12,17,468,17,{stroke:"#d5e4df"});
    line(scale(0),0,scale(0),34,{stroke:"#627673","stroke-dasharray":"3 3"});
    const color = Number(row.low) <= 0 && Number(row.high) >= 0 ? "#996011" : "#096b58";
    line(scale(row.low),17,scale(row.high),17,{stroke:color,"stroke-width":4,"stroke-linecap":"round"});
    svg(plot,"circle",{cx:scale(row.mean),cy:17,r:6,fill:color,stroke:"white","stroke-width":1.5});
  }
  if (/\(sensitivity of [\w-]+, [\w-]+\) · estimate moved by [-.\d]+, direction changed$/m.test(task.findings)) {
    add(card, "footer", "The estimated direction changed in the sensitivity check. Review both comparisons before drawing a conclusion.");
  }
  return card;
};
