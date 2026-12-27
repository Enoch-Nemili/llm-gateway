/* Shared feel for the project sites: light that follows the pointer, cards that lean, buttons that pull, headings that rise. */
(() => {
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches, fine = matchMedia("(hover: hover) and (pointer: fine)").matches;
  /* Headings rise word by word. The full text stays readable to screen readers. */
  document.querySelectorAll("h1, .sec-head h2").forEach(h => {
    const text = h.textContent.trim(); h.setAttribute("aria-label", text);
    h.innerHTML = text.split(/\s+/).map((w, i) => `<span class="w" aria-hidden="true"><span style="--n:${i}">${w}</span></span>`).join(" ");
  });
  const seen = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { e.target.classList.add("rise"); seen.unobserve(e.target); } }), { threshold: .3 });
  document.querySelectorAll("h1, .sec-head h2").forEach(h => calm ? h.classList.add("rise") : seen.observe(h));
  if (calm || !fine) return;
  /* Cards lean toward the pointer and catch its light. */
  document.querySelectorAll(".card, .pane, .metrics > div, ul.limits li").forEach(c => {
    const small = c.matches(".metrics > div, .card, ul.limits li"); c.classList.add("lit"); let q = 0;
    c.addEventListener("pointermove", e => { if (q) return; q = requestAnimationFrame(() => { q = 0; const b = c.getBoundingClientRect(), x = (e.clientX - b.left) / b.width, y = (e.clientY - b.top) / b.height; c.style.setProperty("--x", x * 100 + "%"); c.style.setProperty("--y", y * 100 + "%"); if (small) c.style.transform = `perspective(900px) rotateX(${(.5 - y) * 7}deg) rotateY(${(x - .5) * 9}deg) translateZ(8px)`; }); });
    c.addEventListener("pointerleave", () => { cancelAnimationFrame(q); q = 0; c.style.transform = ""; });
  });
  /* Main buttons pull slightly toward the pointer. */
  document.querySelectorAll(".cta .btn").forEach(b => { b.addEventListener("pointermove", e => { const r = b.getBoundingClientRect(); b.style.transform = `translate(${(e.clientX - r.left - r.width / 2) * .18}px,${(e.clientY - r.top - r.height / 2) * .3}px)`; }); b.addEventListener("pointerleave", () => { b.style.transform = ""; }); });
})();
