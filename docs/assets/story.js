/* "Follow one request": scrolling moves a stack of panels. Also the race between the two runs. */
(() => {
  const $ = s => document.querySelector(s), box = $("#story"), cards = [...document.querySelectorAll(".scard")], steps = [...document.querySelectorAll(".sstep")], calm = matchMedia("(prefers-reduced-motion: reduce)").matches, wide = matchMedia("(min-width: 901px)"), N = cards.length;
  const Q = "Explain the CAP theorem and compare it with PACELC."; $("#s-score").innerHTML = GW.parts(Q).map(p => `<div><span>${p.k}</span><i><b style="--w:${p.v / .5 * 100}%"></b></i><em>+${p.v.toFixed(2)}</em></div>`).join("") + `<p>Score <strong>${GW.complexity(Q).toFixed(3)}</strong>, over the 0.5 line, so it goes to the large model.</p>`;
  $("#s-pips").innerHTML = "<i></i>".repeat(30); const pips = [...$("#s-pips").children]; let now = -1, q = 0;
  const pinned = () => wide.matches && !calm;
  function frame() { q = 0; if (!pinned()) { cards.forEach(c => { c.style.cssText = ""; c.classList.add("on"); }); pips.forEach((p, i) => p.classList.toggle("used", i > 23)); return; }
    const b = box.getBoundingClientRect(), p = Math.max(0, Math.min(1, -b.top / (b.height - innerHeight))) * (N - 1), k = Math.round(p); box.style.setProperty("--p", p / (N - 1));
    cards.forEach((c, i) => { const d = i - p; c.style.transform = d < 0 ? `translate3d(${d * 58}%,${d * -6}%,${d * -60}px) rotateY(${-d * -34}deg) rotateZ(${d * 5}deg)` : `translate3d(${d * 34}px,${d * -40}px,${-d * 150}px) rotateY(-7deg)`; c.style.opacity = d < 0 ? Math.max(0, 1 + d * 1.5) : Math.max(0, 1 - Math.max(0, d - .05) * .3); c.style.zIndex = N - i; c.style.visibility = d < -.7 ? "hidden" : ""; });
    pips.forEach((e, i) => e.classList.toggle("used", i >= 30 - Math.max(0, Math.min(30, (p - .55) * 38)))); if (k !== now) { now = k; steps.forEach((s, i) => s.classList.toggle("on", i === k)); cards.forEach((c, i) => c.classList.toggle("on", i === k)); } }
  const ask = () => { if (!q) q = requestAnimationFrame(frame); }; addEventListener("scroll", ask, { passive: true }); addEventListener("resize", ask); wide.addEventListener("change", ask); frame();
  steps.forEach((s, i) => s.querySelector("button").onclick = () => { if (pinned()) scrollTo({ top: scrollY + box.getBoundingClientRect().top + (box.offsetHeight - innerHeight) * i / (N - 1), behavior: "smooth" }); });
  /* Race: the two measured totals, 60 times faster than real life. */
  const A = 429, B = 240, SPEED = 60; let id = 0; const dotsA = $("#race-a"), dotsB = $("#race-b"); [dotsA, dotsB].forEach(e => { e.innerHTML = "<i></i>".repeat(38); });
  function put(e, k, label, s, end) { [...e.children].forEach((d, i) => d.classList.toggle("y", i < Math.floor(k * 38 + 1e-6))); $(label).textContent = Math.round(Math.min(s, end)) + " s"; }
  function race() { const me = ++id, t0 = performance.now(); $("#race-say").textContent = "Racing…"; (function f(n) { if (me !== id) return; const s = calm ? A : (n - t0) / 1000 * SPEED; put(dotsA, Math.min(1, s / A), "#race-as", s, A); put(dotsB, Math.min(1, s / B), "#race-bs", s, B); $("#race-say").textContent = s < B ? "Racing…" : s < A ? "The gateway is done. The other one is still going." : "Same 38 questions, all answered correctly. The gateway finished 189 seconds sooner."; if (s < A) requestAnimationFrame(f); })(t0); }
  $("#race-go").onclick = race; new IntersectionObserver((e, o) => { if (e[0].isIntersecting) { o.disconnect(); race(); } }, { threshold: .6 }).observe($("#race"));
})();
