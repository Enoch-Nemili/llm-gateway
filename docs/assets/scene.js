/* The gateway, running. Every dot is a request that really goes through the routing score, the exact cache,
   the rate limiter and the circuit breaker, so breaking a model shows what the project does about it. */
(() => {
  const $ = s => document.querySelector(s), stage = $("#stage"), cv = $("#flow"), g = cv.getContext("2d"), calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const LIMIT = 8, OPEN_FOR = 5, pick = a => a[Math.random() * a.length | 0], num = () => 2 + (Math.random() * 97 | 0);
  const EASY = [() => `What is ${num()} times ${num()}?`, () => `Convert ${num()} miles to km`, () => `Is order ${num()}${num()} shipped?`, () => `Spell the number ${num()}`, () => `Which day is ${1 + num() % 28} May?`, () => `Translate "table ${num()}" to Spanish`];
  const HARD = [() => `Explain why query ${num()} is slow and compare two fixes`, () => `Debug this step by step: def f(x): return x / ${num()}`, () => `Design a cache for ${num()} teams and explain the trade-offs`, () => `Analyze plan ${num()} and compare the pros and cons`];
  const C = { in: "236,232,225", small: "34,211,238", large: "255,70,85", cache: "62,230,168", bad: "255,70,85" }, DARK = { in: "52,66,80", small: "6,126,150", large: "214,41,58", cache: "15,130,88", bad: "214,41,58" };
  let W = 0, H = 0, G, N, dots = [], rings = [], t = 0, last = 0, due = 0, mx = 0, my = 0, px = 0, py = 0, live = false, gate = 0;
  const cache = new Map(), recent = [], bucket = { left: 10, at: 0 }, count = { small: 0, large: 0, cache: 0, refused: 0 }, model = { small: { down: false, fails: 0, until: 0 }, large: { down: false, fails: 0, until: 0 } }, glow = { small: 0, large: 0, cache: 0, refused: 0 };
  const light = () => document.documentElement.dataset.theme === "light", say = (s, c = "") => { const e = $("#say"); e.textContent = s; e.className = c; };

  function size() {
    const d = Math.min(devicePixelRatio || 1, 1.75); W = cv.clientWidth; H = cv.clientHeight; cv.width = W * d; cv.height = H * d; g.setTransform(d, 0, 0, d, 0, 0);
    const o = cv.getBoundingClientRect(), at = id => { const b = $("#n-" + id).getBoundingClientRect(); return { x: b.left - o.left + (id === "refused" ? b.width / 2 : 4), y: b.top - o.top + (id === "refused" ? 4 : b.height / 2) }; };
    N = { cache: at("cache"), small: at("small"), large: at("large"), refused: at("refused") }; const wide = W > 900; G = { x: wide ? W * .605 : W * .4, y: wide ? H * .45 : N.small.y, r: wide ? Math.min(H * .27, 165) : 78 };
  }
  const bez = (p, k) => { const m = 1 - k, a = m * m * m, b = 3 * m * m * k, c = 3 * m * k * k, d = k * k * k; return [a * p[0] + b * p[2] + c * p[4] + d * p[6], a * p[1] + b * p[3] + c * p[5] + d * p[7]]; };
  const inbound = y => { const e = G.y + (y / H - .5) * G.r * .9; return [-30, y, G.x * .45, y, G.x * .62, e, G.x, e]; };
  const outbound = (y, to) => { const n = N[to]; return to === "refused" ? [G.x, y, G.x + G.r * .75, y + 24, n.x, G.y + G.r, n.x, n.y] : [G.x, y, G.x + (n.x - G.x) * .5, y, G.x + (n.x - G.x) * .45, n.y, n.x, n.y]; };
  const hop = (a, b) => { const p = N[a], q = N[b], k = -Math.min(120, W * .12); return [p.x, p.y, p.x + k, p.y, q.x + k, q.y, q.x, q.y]; };

  /* What the gateway decides for one request. */
  function decide(d) {
    bucket.left = Math.min(10, bucket.left + (t - bucket.at) * LIMIT); bucket.at = t; if (!d.mine) { if (bucket.left < 1) return "refused"; bucket.left--; }
    const key = GW.normalise(d.text); if (cache.has(key)) return "cache";
    d.key = key; d.score = GW.complexity(d.text); const want = d.score >= .5 ? "large" : "small", other = want === "large" ? "small" : "large";
    if (t < model[want].until) { d.skipped = want; return other; } return want;
  }
  const name = m => m === "large" ? "large model" : "small model";
  function arrive(d) {
    const to = d.to; glow[to] = 1; rings.push({ x: N[to].x, y: N[to].y, a: 1, c: to === "refused" ? "bad" : to });
    if (to === "small" || to === "large") {
      const m = model[to]; if (m.down || t < m.until) {
        if (m.down) { m.fails++; if (m.fails === 3) { m.until = Infinity; say(`Three failures in a row. The gateway has stopped trying the ${name(to)}.`, "bad"); } else if (m.fails < 3) say(`The ${name(to)} didn't answer. Trying the other one.`, "bad"); }
        const other = to === "large" ? "small" : "large"; if (d.tried) { if (d.mine) say("Both models are down, so your question got an error. Click one to bring it back.", "bad"); return false; }
        d.tried = true; d.path = hop(to, other); d.to = other; d.leg = 2; d.k = 0; return true;
      }
      m.fails = 0; cache.set(d.key, 1); if (cache.size > 60) cache.delete(cache.keys().next().value); recent.push(d.text); if (recent.length > 14) recent.shift();
    }
    count[to]++; $("#c-" + to).textContent = count[to].toLocaleString("en-US");
    if (d.mine) say(to === "cache" ? "Answered from the cache. No model was needed." : d.tried || d.skipped ? `Your question went to the ${name(to)}, because the other one is down.` : `Your question scored ${d.score.toFixed(3)}, so it went to the ${name(to)}.`, to === "cache" ? "good" : "");
    return false;
  }
  function add(text, mine) { const y = mine ? G.y : H * (.12 + Math.random() * .76); dots.push({ text, mine, y, path: inbound(y), leg: 0, k: 0, v: mine ? .62 : .42 + Math.random() * .2 }); }
  function step(dt) {
    t += dt; const rate = +$("#rate").value; due += dt * rate; while (due > 1) { due--; if (dots.length < 170) add(recent.length > 4 && Math.random() < .28 ? pick(recent) : pick(Math.random() < .3 ? HARD : EASY)(), false); }
    for (const m of [model.small, model.large]) if (!m.down && m.until === Infinity) m.until = t + OPEN_FOR;
    dots = dots.filter(d => { d.k += dt * d.v * (d.leg === 1 ? 1.35 : d.leg === 2 ? 1.6 : 1); if (d.k < 1) return true; if (d.leg === 0) { gate = 1; const y = d.path[7]; d.to = decide(d); d.leg = 1; d.k = 0; d.path = outbound(y, d.to); return true; } return arrive(d); });
    rings = rings.filter(r => (r.a -= dt * 1.8) > 0); gate *= Math.exp(-dt * 5); for (const k in glow) glow[k] *= Math.exp(-dt * 4); px += (mx - px) * Math.min(1, dt * 5); py += (my - py) * Math.min(1, dt * 5);
  }
  function hoop(front) {
    const P = light() ? DARK : C, tilt = .3 + px * .12; g.lineCap = "butt";
    [[1, 3.2, 26, .16], [.84, 1.4, 60, -.28], [1.17, 1, 90, .09]].forEach(([s, w, n, spin], j) => { const R = G.r * s; g.lineWidth = w; for (let i = 0; i < n; i++) { if (j === 0 && i % 13 > 9 || j === 1 && i % 3 === 0) continue; const a = i / n * 6.2832 + t * spin, b = a + 6.2832 / n * (j === 2 ? .3 : .82), side = Math.cos((a + b) / 2) > 0; if (side !== front) continue; const lit = .5 + .5 * Math.sin(a * 2 + t * 1.5); g.strokeStyle = `rgba(${j === 0 ? P.small : P.in},${(front ? .85 : .3) * (j === 0 ? .55 + lit * .45 : .42) + gate * .15})`; g.beginPath(); g.ellipse(G.x, G.y, R * tilt, R, py * .1, a, b); g.stroke(); } });
  }
  function draw() {
    const P = light() ? DARK : C; g.globalCompositeOperation = "source-over"; g.clearRect(0, 0, W, H);
    /* Tracks */
    g.lineWidth = 1; for (let i = 0; i < 9; i++) { const p = inbound(H * (.12 + i * .095)), s = g.createLinearGradient(0, 0, G.x, 0); s.addColorStop(0, `rgba(${P.in},0)`); s.addColorStop(1, `rgba(${P.in},.16)`); g.strokeStyle = s; g.beginPath(); g.moveTo(p[0], p[1]); g.bezierCurveTo(...p.slice(2)); g.stroke(); }
    for (const to of ["cache", "small", "large", "refused"]) { const p = outbound(G.y, to), off = to !== "cache" && to !== "refused" && t < model[to].until; g.setLineDash(off ? [3, 9] : []); g.strokeStyle = `rgba(${P[to] || P.bad},${off ? .3 : .26 + glow[to] * .4})`; g.lineWidth = 1.2 + glow[to] * 1.6; g.beginPath(); g.moveTo(p[0], p[1]); g.bezierCurveTo(...p.slice(2)); g.stroke(); } g.setLineDash([]);
    const core = g.createRadialGradient(G.x, G.y, 0, G.x, G.y, G.r * 1.5); core.addColorStop(0, `rgba(${P.small},${light() ? .14 : .15 + gate * .12})`); core.addColorStop(1, `rgba(${P.small},0)`); g.fillStyle = core; g.fillRect(G.x - G.r * 1.6, G.y - G.r * 1.6, G.r * 3.2, G.r * 3.2); hoop(false);
    /* Requests, each with a tapering tail */
    if (!light()) g.globalCompositeOperation = "lighter"; g.lineCap = "round";
    for (const d of dots) { const c = d.leg === 0 ? P.in : P[d.to] || P.bad, n = d.mine ? 16 : 9, len = d.mine ? .2 : .13; let q = bez(d.path, Math.max(0, d.k - len)); const fade = d.leg === 0 ? (W > 900 ? Math.max(.13, Math.min(1, (q[0] / G.x - .62) * 3.2)) : Math.min(1, .3 + Math.max(0, q[0]) / G.x)) : 1; for (let i = 1; i <= n; i++) { const s = bez(d.path, Math.max(0, d.k - len * (1 - i / n))); g.strokeStyle = `rgba(${c},${i / n * fade * .9})`; g.lineWidth = i / n * (d.mine ? 6 : 2.6); g.beginPath(); g.moveTo(q[0], q[1]); g.lineTo(s[0], s[1]); g.stroke(); q = s; }
      if (d.mine) { const r = g.createRadialGradient(q[0], q[1], 0, q[0], q[1], 34); r.addColorStop(0, `rgba(${c},.75)`); r.addColorStop(1, `rgba(${c},0)`); g.fillStyle = r; g.beginPath(); g.arc(q[0], q[1], 34, 0, 7); g.fill(); d.at = q; } }
    for (const r of rings) { g.strokeStyle = `rgba(${P[r.c]},${r.a * .8})`; g.lineWidth = 1.5; g.beginPath(); g.arc(r.x, r.y, (1 - r.a) * 40 + 4, 0, 7); g.stroke(); }
    g.globalCompositeOperation = "source-over"; hoop(true);
    const mine = dots.find(d => d.mine && d.at), tag = $("#tag"); tag.hidden = !mine; if (mine) { tag.style.transform = `translate(${Math.min(mine.at[0] + 16, W - tag.offsetWidth - 8)}px,${mine.at[1] - 46}px)`; tag.textContent = mine.leg === 0 ? "Your question" : mine.to === "refused" ? "Refused" : mine.to === "cache" ? "Cache hit" : `Score ${mine.score.toFixed(3)}`; }
    for (const id of ["small", "large"]) { const m = model[id], s = m.down ? (m.until === Infinity ? "Offline, being skipped" : "Offline") : t < m.until ? `Rejoining in ${Math.ceil(m.until - t)} s` : "Click to break it", e = $(`#n-${id} em`); if (e.textContent !== s) { e.textContent = s; $("#n-" + id).classList.toggle("down", m.down || t < m.until); $("#n-" + id).setAttribute("aria-pressed", m.down); } }
  }
  function loop(now) { if (!live) return; const dt = Math.min(.05, (now - last) / 1000 || 0); last = now; step(dt); draw(); requestAnimationFrame(loop); }
  const run = on => { if (on && !live && !calm) { live = true; last = performance.now(); requestAnimationFrame(loop); } else if (!on) live = false; };
  /* With reduced motion, requests are worked out at once and the picture stays still. */
  const settle = () => { if (calm) { for (let i = 0; i < 400 && dots.some(d => d.mine); i++) step(.02); draw(); } };
  for (const id of ["small", "large"]) $("#n-" + id).onclick = () => { const m = model[id]; m.down = !m.down; if (m.down) { m.fails = 0; m.until = 0; say(`You broke the ${name(id)}. Watch where its requests go.`, "bad"); } else { m.until = m.until === Infinity ? t + OPEN_FOR : 0; say(`The ${name(id)} is back. The gateway waits a moment before trusting it again.`, "good"); } if (calm) draw(); };
  $("#ask").onsubmit = e => { e.preventDefault(); const q = $("#q").value.trim(); if (!q) return; dots.forEach(d => { d.mine = false; }); add(q, true); say("Your question is on its way."); settle(); };
  document.querySelectorAll("#tries button").forEach(b => b.onclick = () => { $("#q").value = b.dataset.q; $("#ask").requestSubmit(); });
  $("#rate").oninput = () => { const r = +$("#rate").value; $("#ratev").textContent = r + " a second"; if (r > LIMIT) say(`That's over this team's limit of ${LIMIT} a second, so the extra requests are refused.`, "bad"); };
  stage.addEventListener("pointermove", e => { const b = stage.getBoundingClientRect(); mx = (e.clientX - b.left) / W * 2 - 1; my = (e.clientY - b.top) / H * 2 - 1; });
  addEventListener("resize", () => { size(); dots = dots.filter(d => d.mine); draw(); }); let onscreen = false; new IntersectionObserver(e => { onscreen = e[0].isIntersecting; run(onscreen && !document.hidden); }).observe(stage); document.addEventListener("visibilitychange", () => run(onscreen && !document.hidden));
  size(); for (let i = 0; i < (calm ? 160 : 110); i++) step(.03); draw(); document.fonts?.ready.then(() => { size(); draw(); });
})();
