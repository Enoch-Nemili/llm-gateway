/* llm-gateway's routing score (router.py) and rate limiter (limits.py), in JavaScript. */
(function (root) {
  const REASON = /\b(why|explain|compare|trade-?offs?|step[- ]by[- ]step|prove|derive|design|analy[sz]e|debug|optimi[sz]e|pros and cons|implications?)\b/gi, CODE = /```|\bdef |\bclass |\bfunction\b|;[^\S\n]*$|\{[^\S\n]*$/m;
  const r3 = x => { const y = x * 1000, f = Math.floor(y); return (Math.abs(y - f - .5) < 1e-9 ? (f % 2 ? f + 1 : f) : Math.round(y)) / 1000; };
  function parts(text) {
    const words = text.split(/\s+/).filter(Boolean).length, hits = text.match(REASON) || [];
    return [{ k: "Length", why: `${words} word${words === 1 ? "" : "s"}`, v: Math.min(words / 150, 1) * .4 }, { k: "Code", why: CODE.test(text) ? "looks like code" : "none", v: CODE.test(text) ? .35 : 0 },
      { k: "Thinking words", why: hits.length ? [...new Set(hits.map(h => h.toLowerCase()))].join(", ") : "none", v: Math.min(hits.length, 2) * .25 }, { k: "Several questions", why: (text.split("?").length - 1) + " question marks", v: text.split("?").length > 2 ? .15 : 0 }];
  }
  const complexity = text => r3(Math.min(parts(text).reduce((s, p) => s + p.v, 0), 1));
  class Bucket { constructor(perMin) { this.n = perMin; this.t = perMin; this.at = 0; } take(now) { this.t = Math.min(this.n, this.t + (now - this.at) * this.n / 60); this.at = now; if (this.t < 1) return { ok: false, wait: Math.round((1 - this.t) / (this.n / 60) * 100) / 100 }; this.t -= 1; return { ok: true }; } }
  const normalise = t => t.replace(/\s+/g, " ").trim().toLowerCase();
  root.GW = { parts, complexity, Bucket, normalise };
})(typeof window === "undefined" ? module.exports : window);
