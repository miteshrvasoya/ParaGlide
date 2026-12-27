// One command on its way: straight in, or circling in the language model first.
{
  const $ = (s) => document.querySelector(s), svg = $("#flight");
  const FAST = "M70 90 C170 60 210 120 300 130 S430 150 500 165 S700 200 800 230 S980 280 1110 300";
  const LOOP = "M70 90 C170 60 210 120 300 130 S430 150 500 165 C590 185 700 190 740 130 C770 80 700 30 645 55 C590 85 610 160 680 160 C760 160 770 90 715 70 C660 50 620 110 660 160 C690 200 740 215 800 230 S980 280 1110 300";
  const STOPS = [[70, 90, "You speak", "microphone"], [300, 130, "Speech to text", "Whisper"], [500, 165, "Instant matcher", "no model"], [685, 105, "Language model", "only if needed"], [800, 230, "Check", "allowed? risky?"], [1110, 300, "Your app", "runs the call"]];
  const CMDS = [
    { say: "Unpaid sales invoices this month", texts: ["Sound streams to your voice server while you are still talking. The end is one second of silence.", "Whisper has been writing along, so only the last piece is left to do.", "It knows your screens, filters, names and dates. Every word is explained, so it's sure.", "", "The screen and both filters are in the list your app sent. Nothing changes, so no question is asked.", "Your own open function runs with status and dates filled in."], times: ["1.0 s", "0.5 to 0.8 s", "under 1 ms", "", "", "about 150 ms"] },
    { say: "Only the unpaid ones", model: 1, texts: ["Sound streams to your voice server while you are still talking.", "The sentence is written down on your server.", "\"The ones\" points to what's on screen, which the matcher can't settle. It passes instead of guessing.", "The model gets the sentence, a text description of the screen and the calls it may choose from. It answers with one of them.", "The answer is held against your app's list. A wrong name goes back to the model, never to your app.", "Your app shows the result, exactly as if a person had used the filters."], times: ["1.0 s", "0.5 to 0.8 s", "under 1 ms", "2 to 7 s", "", ""] },
    { say: "Create a purchase order for 50 reams", model: 1, texts: ["Sound streams to your voice server while you are still talking.", "The sentence is written down on your server.", "This would change data, so the matcher leaves it alone.", "The model picks your createPurchaseOrder action and fills in the quantity and product.", "The action is marked as risky. The person sees the question and has to say or click yes.", "Your handler calls your own API with the signed-in user's rights."], times: ["1.0 s", "0.5 to 0.8 s", "under 1 ms", "2 to 7 s", "asks first", ""] },
  ];
  svg.innerHTML = `<path d="M0 380V330C200 300 420 356 640 336S1020 318 1200 322V380Z" fill="#0b3d45"/>
    <path id="fast" d="${FAST}" fill="none"/><path id="loop" d="${LOOP}" fill="none"/><path id="route" fill="none" stroke="#7fc4c2" stroke-width="3" stroke-dasharray="3 9" stroke-linecap="round"/><path id="flown" fill="none" stroke="#ff6547" stroke-width="5" stroke-linecap="round"/>
    ${STOPS.map(([x, y, n, s], i) => `<g id="s${i}"><circle cx="${x}" cy="${y}" r="${i === 3 ? 0 : 9}" fill="#e6f4ef"/><text x="${i === 5 ? x + 60 : i === 3 ? x + 95 : x}" y="${i === 3 ? 58 : y + 38}" text-anchor="${i === 5 ? "end" : i === 3 ? "start" : "middle"}">${n}</text><text class="sub" x="${i === 5 ? x + 60 : i === 3 ? x + 95 : x}" y="${i === 3 ? 79 : y + 59}" text-anchor="${i === 5 ? "end" : i === 3 ? "start" : "middle"}">${s}</text></g>`).join("")}
    <g id="glider"><path d="M-34 -34C-24 -58 24 -58 34 -34C22 -42 12 -42 0 -37C-12 -42 -22 -42 -34 -34Z" fill="#ff6547"/><path d="M-32 -35 0 0 32 -35M-11 -40 0 0 11 -40" fill="none" stroke="#e6f4ef" stroke-width="1.500"/><circle r="6" fill="#ffdf8c"/></g>`;
  const fast = $("#fast"), loop = $("#loop"), flown = $("#flown"), pos = $("#pos");
  let cmd = 0, path = fast, long = 1, marks = [], stage = -1, going = 0;
  function nearest(p, [x, y], after) { let best = after, d = 1e9; for (let l = after; l <= long; l += 4) { const q = p.getPointAtLength(l), e = Math.hypot(q.x - x, q.y - y); if (e < d - .5) { d = e; best = l; } } return best; }
  function choose(n) {
    cmd = n; path = CMDS[n].model ? loop : fast; long = path.getTotalLength(); stage = -1; marks = [];
    let l = 0; STOPS.forEach((s, i) => { if (i === 3) { marks.push(CMDS[n].model ? marks[2] + 70 : Infinity); return; } l = nearest(path, s, i === 4 && CMDS[n].model ? long * .6 : l); marks.push(l); });
    $("#route").setAttribute("d", path.getAttribute("d")); flown.setAttribute("d", path.getAttribute("d")); flown.style.strokeDasharray = long;
    $("#s3").setAttribute("opacity", CMDS[n].model ? 1 : .45);
    [...$("#pick").children].forEach((b, i) => b.setAttribute("aria-pressed", i === n));
    place(+pos.value);
  }
  function place(v) {
    const l = long * v / 1000, p = path.getPointAtLength(l), q = path.getPointAtLength(Math.min(long, l + 3));
    $("#glider").setAttribute("transform", `translate(${p.x} ${p.y}) rotate(${Math.max(-16, Math.min(16, (q.y - p.y) * 9))})`);
    flown.style.strokeDashoffset = long - l;
    const box = svg.parentElement;                               // on a phone, keep the glider in view
    box.scrollLeft = p.x / 1200 * svg.clientWidth - box.clientWidth / 2;
    let s = 0; marks.forEach((m, i) => { if (m <= l + 2) s = i; });
    if (s !== stage) { stage = s; $("#stname").textContent = STOPS[s][2]; $("#sttext").textContent = CMDS[cmd].texts[s]; $("#sttime").textContent = CMDS[cmd].times[s]; }
  }
  function fly(on = !going) {
    cancelAnimationFrame(going); going = 0; $("#fly").textContent = on ? "Pause" : "Fly"; if (!on) return;
    if (+pos.value >= 1000) pos.value = 0;
    let last = performance.now(), v = +pos.value; const time = CMDS[cmd].model ? 19000 : 13000;
    const step = (t) => { v += Math.min(60, t - last) / time * 1000; last = t; pos.value = v; place(Math.min(1000, v)); if (v >= 1000) return fly(false); going = requestAnimationFrame(step); };
    going = requestAnimationFrame(step);
  }
  $("#pick").append(...CMDS.map((c, i) => { const b = document.createElement("button"); b.type = "button"; b.textContent = c.say; b.onclick = () => { fly(false); pos.value = 0; choose(i); fly(true); }; return b; }));
  pos.oninput = () => { fly(false); place(+pos.value); }; $("#fly").onclick = () => fly(); choose(0);

  const tabs = [...document.querySelectorAll("[role=tab]")];
  const pick = (t) => tabs.forEach((x) => { const on = x === t; x.setAttribute("aria-selected", on); x.tabIndex = on ? 0 : -1; document.getElementById(x.getAttribute("aria-controls")).hidden = !on; });
  tabs.forEach((t, i) => { t.onclick = () => pick(t); t.onkeydown = (e) => { const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (d) { const n = tabs[(i + d + tabs.length) % tabs.length]; pick(n); n.focus(); } }; });
}
