"use strict";

// A self-contained exercise. No credentials, persistence or provider requests.
(() => {
  const launch = document.getElementById("try-demo");
  if (!launch) return;
  launch.onclick = () => {
    const times = [10, 12, 11, 13, 12, 42, 11, 13, 12];
    const mean = values => values.reduce((sum, n) => sum + n, 0) / values.length;
    const median = values => {
      const sorted = [...values].sort((a, b) => a - b);
      return (sorted[Math.floor((sorted.length - 1) / 2)] +
        sorted[Math.floor(sorted.length / 2)]) / 2;
    };
    const base = times.filter((_, i) => i !== 5);
    const demo = el("dialog", null, "demo");
    demo.setAttribute("aria-labelledby", "demo-title");
    const heading = el("h2", "Can one slow request change the story?");
    heading.id = "demo-title";
    const exit = button("Back to sign in", () => demo.close());
    const top = group("demo-top", el("strong", "LOCAL DEMO"), exit);
    const plot = group("demo-plot");
    const graphic = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    graphic.setAttribute("role", "img");
    graphic.setAttribute("viewBox", "0 0 360 124");
    const metric = (name, stat) => {
      const output = el("strong");
      const card = group("demo-stat", el("span", name), output,
        el("small", stat(base).toFixed(2) + " ms without #6"));
      return {card, update: () => {output.textContent = stat(times).toFixed(2) + " ms";}};
    };
    const average = metric("Mean", mean);
    const middle = metric("Median", median);
    const slider = el("input"), value = el("strong");
    slider.type = "range";
    slider.min = "15";
    slider.max = "90";
    slider.value = "42";
    slider.id = "demo-time";
    const label = el("label", "Request #6");
    label.htmlFor = slider.id;
    const adjustment = group("demo-adjust", group("row", label, value), slider);
    const findings = group("demo-findings");
    const step = el("h3");
    step.tabIndex = -1;
    const detail = el("p");
    const choices = group("actions");
    const stage = group("demo-stage", step, detail, choices);
    const chartNode = (name, attrs, text) => {
      const node = document.createElementNS(graphic.namespaceURI, name);
      for (const [key, val] of Object.entries(attrs)) node.setAttribute(key, val);
      if (text) node.textContent = text;
      graphic.append(node);
    };
    function draw() {
      times[5] = Number(slider.value);
      value.textContent = slider.value + " ms";
      slider.setAttribute("aria-valuetext", value.textContent);
      graphic.replaceChildren();
      graphic.setAttribute("aria-label", "Response times in milliseconds: " + times.join(", "));
      times.forEach((n, i) => {
        const x = 20 + i * 40;
        const height = Math.round((n / Number(slider.max)) * 80);
        chartNode("rect", {x: x - 12, y: 101 - height, width: 24, height,
          rx: 3, fill: i === 5 ? "#0a705c" : "#92cabb"});
        chartNode("text", {x, y: 94 - height, "text-anchor": "middle",
          "font-size": 12, fill: "#163e36"}, String(n));
        chartNode("text", {x, y: 117, "text-anchor": "middle",
          "font-size": 10, fill: "#526665"}, "#" + (i + 1));
      });
      average.update();
      middle.update();
    }
    function show(title, body, ...actions) {
      step.textContent = title;
      detail.textContent = body;
      choices.replaceChildren(...actions);
      step.focus();
    }
    function reset() {
      slider.disabled = false;
      adjustment.hidden = false;
      findings.replaceChildren();
      show("1 · Explore the data",
        "Move the slider, then ask a simulated collaborator to compare the mean and median with and without request #6.",
        button("Simulate handoff", review, "primary", "graph"));
    }
    function review() {
      slider.disabled = true;
      adjustment.hidden = true;
      findings.replaceChildren(el("small", "SIMULATED REPLY · 9 OBSERVATIONS"),
        el("strong", "“The mean rose to " + mean(times).toFixed(2) +
          " ms, so most requests must have slowed down.”"));
      show("2 · Review the conclusion", "Does the evidence support this claim?",
        button("Challenge conclusion", challenge, "primary"),
        button("Accept conclusion", reconsider));
    }
    function reconsider() {
      show("Look again at the other eight requests",
        "They stayed exactly the same. The mean can change when just one observation changes. What happened to the median?",
        button("Challenge conclusion", challenge, "primary"));
    }
    function challenge() {
      findings.replaceChildren(el("small", "CORRECTED FINDING"),
        el("strong", "One slow request raised the mean. The median stayed at 12 ms."));
      show("3 · Check the evidence",
        "With request #6 included, the mean rose from " + mean(base).toFixed(2) +
        " to " + mean(times).toFixed(2) + " ms. The eight other times were unchanged. Keep the slow request unless you have evidence it was recorded incorrectly.",
        button("Try another value", () => {reset(); slider.focus();}),
        button("Finish review", () => demo.close(), "primary"));
    }
    slider.oninput = draw;
    plot.append(el("small", "SAMPLE RESPONSE TIMES · MILLISECONDS"), graphic, adjustment);
    demo.append(top, heading, el("p", "Runs in this browser with sample data. Nothing is sent or saved."),
      group("demo-grid", plot, group("demo-metrics", average.card, middle.card)),
      findings, stage);
    demo.addEventListener("close", () => {demo.remove(); launch.focus();}, {once:true});
    document.body.append(demo);
    draw();
    reset();
    demo.showModal();
    slider.focus({preventScroll: true});

  };
  if (new URLSearchParams(location.search).get("demo") === "1") launch.click();
})();
