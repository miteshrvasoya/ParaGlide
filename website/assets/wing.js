// The wing: its cells are the sound of a voice, its lines hold the words of a command.
{
  const $ = (s) => document.querySelector(s), svg = $("#wing"), hero = $("#hero"), load = $("#payload");
  const LINES = [
    [["Open", ""], ["unpaid", "status"], ["purchase bills", "screen"], ["from Apex Traders", "supplier"], ["for last month", "dates"]],
    [["What were", "question"], ["total sales", "number"], ["this month", "dates"]],
    [["Pichle mahine ke", "dates"], ["sales invoices", "screen"], ["dikhao", ""]],
  ];
  const N = 27, NS = "http://www.w3.org/2000/svg", cells = [], ropes = [];
  const add = (cls) => { const p = document.createElementNS(NS, "path"); for (const k in cls) p.setAttribute(k, cls[k]); svg.append(p); return p; };
  for (let i = 0; i < 26; i++) ropes.push(add({ fill: "none", stroke: "#eaf7f3", "stroke-width": "1.1", opacity: ".75" }));
  const paint = (i) => { const d = Math.abs(i - (N - 1) / 2); return d < 1 ? ["#ffdf8c", "#e0b456"] : d < 4 ? ["#fff6ec", "#d5cfc6"] : d > 11 ? ["#0b3d45", "#062a30"] : ["#ff6547", "#c93c22"]; };
  for (let i = 0; i < N; i++) cells.push([add({ fill: paint(i)[0] }), add({ fill: paint(i)[1] })]);

  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let run = !calm, line = 0, lit = -1, W = 0, H = 0, spots = [], tilt = 0, aim = 0, seen = true, last = 0, sound = null, heard = null;
  const level = new Float32Array(N);

  function say(n) {
    line = n; lit = -1;
    load.replaceChildren(...LINES[n].map(([w, role]) => { const s = document.createElement("span"), r = document.createElement("small"); s.append(w); if (role) { r.textContent = role; s.append(r); } return s; }));
    measure();
  }
  function measure() {
    const b = hero.getBoundingClientRect(); W = b.width; H = b.height;
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    spots = [...load.children].map((s) => { const r = s.getBoundingClientRect(); return [r.left - b.left + r.width / 2, r.top - b.top, r.width]; });
  }
  const at = (t, up, span, top, drop) => {                       // a point of the arched wing
    const a = t * 1.2, x = Math.sin(a) / Math.sin(1.2) * span, y = (1 - Math.cos(a)) * drop - up, c = Math.cos(tilt), s = Math.sin(tilt);
    return [W / 2 + x * c - y * s + tilt * 260, top + x * s + y * c];
  };
  const f = (p) => p[0].toFixed(1) + " " + p[1].toFixed(1);
  function draw() {
    const top = (spots[0] ? spots[0][1] : 330) * .4, span = Math.min(W * .47, 640), drop = Math.min(span * .3, 150), thick = Math.min(span * .17, 92);
    const low = [];
    for (let i = 0; i < N; i++) {
      const a = -1 + 2 * i / N, b = a + 2 / N, m = (a + b) / 2;
      const c = (t) => thick * Math.sqrt(Math.max(.08, 1 - (t * .95) ** 2)), up = level[i] * thick * .85;
      const p = [at(a, c(a), span, top, drop), at(m, c(m) + thick * .16 + up, span, top, drop), at(b, c(b), span, top, drop), at(b, 0, span, top, drop), at(m, -thick * .12, span, top, drop), at(a, 0, span, top, drop)];
      const q = [at(a, c(a) * .3, span, top, drop), at(b, c(b) * .3, span, top, drop)];
      cells[i][0].setAttribute("d", `M${f(p[0])}Q${f(p[1])} ${f(p[2])}L${f(p[3])}Q${f(p[4])} ${f(p[5])}Z`);
      cells[i][1].setAttribute("d", `M${f(q[0])}L${f(q[1])}L${f(p[3])}Q${f(p[4])} ${f(p[5])}Z`);
      low.push(at(m, thick * .02, span, top, drop));
    }
    ropes.forEach((r, i) => {
      const from = low[Math.round((i + .5) / ropes.length * (N - 1))], s = spots[Math.min(spots.length - 1, Math.floor(i / ropes.length * spots.length))];
      if (!s) return;
      r.setAttribute("d", `M${f(from)}Q${f([(from[0] + s[0]) / 2 + (s[0] - from[0]) * .1, (from[1] + s[1]) / 2 + 12])} ${f([s[0], s[1] + 2])}`);
    });
  }
  const start = performance.now(); let changed = start;
  function frame(now) {
    if (seen && now - last > 24) {
      last = now;
      const t = (now - start) / 1000, k = Math.floor((now - changed) / 620);
      if (sound) { sound.getByteFrequencyData(heard); for (let i = 0; i < N; i++) { const d = Math.abs(i - 13); level[i] += (heard[2 + d * 3] / 255 - level[i]) * .4; } }
      else for (let i = 0; i < N; i++) {
        const talk = k < LINES[line].length + 1 ? 1 : .15;
        level[i] += (talk * (.3 + .5 * Math.abs(Math.sin(t * 5.1 + i * .9) * Math.sin(t * 2.3 - i * .37))) - level[i]) * .16;
      }
      tilt += (aim + Math.sin(t * .6) * .025 - tilt) * .05;
      if (k !== lit) { lit = k; [...load.children].forEach((s, i) => s.classList.toggle("on", i <= k)); }
      if (now - changed > 7000) { changed = now; say((line + 1) % LINES.length); }
      draw();
    }
    if (run) requestAnimationFrame(frame);
  }
  say(0); level.forEach((_, i) => { level[i] = .2 + .4 * Math.abs(Math.sin(i * .9)); }); draw();
  if (!run) for (const s of load.children) s.classList.add("on");
  new ResizeObserver(() => { measure(); draw(); }).observe(hero);
  document.fonts?.ready.then(() => { measure(); draw(); });
  new IntersectionObserver((e) => { seen = e[0].isIntersecting; }).observe(hero);
  hero.addEventListener("pointermove", (e) => { aim = (e.clientX / innerWidth - .5) * .22; });
  hero.addEventListener("pointerleave", () => { aim = 0; });
  const still = $("#still"), name = () => { still.textContent = run ? "Pause motion" : "Play motion"; };
  still.onclick = () => { run = !run; name(); if (run) { changed = performance.now(); requestAnimationFrame(frame); } };
  name(); if (run) requestAnimationFrame(frame);

  let mic;
  const lift = $("#lift"), note = $("#liftnote");
  if (!navigator.mediaDevices?.getUserMedia) lift.hidden = true;
  lift.onclick = async () => {
    if (mic) { mic.getTracks().forEach((t) => t.stop()); mic = sound = null; lift.textContent = "Move the wing with your voice"; note.textContent = ""; return; }
    try {
      mic = await navigator.mediaDevices.getUserMedia({ audio: true });
      const c = new AudioContext(), a = c.createAnalyser(); a.fftSize = 256; c.createMediaStreamSource(mic).connect(a);
      heard = new Uint8Array(a.frequencyBinCount); sound = a; lift.textContent = "Turn the microphone off";
      note.textContent = "Say something. The sound stays in this page.";
      if (!run) still.click();
    } catch { note.textContent = "The microphone isn't available here."; }
  };
}
