"""Copy the measured results into the README, between the results/sweep markers."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "loadtest" / "results"


def block(text: str, name: str, content: str) -> str:
    return re.sub(
        rf"<!-- {name}:start -->.*?<!-- {name}:end -->",
        f"<!-- {name}:start -->\n{content}\n<!-- {name}:end -->",
        text,
        flags=re.DOTALL,
    )


def main() -> None:
    table = (ROOT / "loadtest" / "RESULTS.md").read_text(encoding="utf-8").strip()
    run = json.loads((OUT / "routing-cache.json").read_text())["summary"]
    g = run["gateway"]
    lines = [
        f"Models `{g['models']['small']}` (small) and `{g['models']['large']}` (large) on Ollama, temperature 0, "
        f"{run.get('concurrency', 1)} request(s) at a time, cache similarity {g['similarity']}, "
        f"routing threshold {g['threshold']}. "
        "Cost is notional (0.10 vs 0.60 per 1k tokens, set in the config) to show relative savings.",
        "",
        table,
    ]
    rl = OUT / "rate-limit.json"
    if rl.exists():
        r = json.loads(rl.read_text())
        lines += [
            "",
            f"**Rate limit:** {r['sent']} rapid requests on a key allowed 30 per minute: "
            f"{r['ok']} served, {r['limited_429']} refused with 429.",
        ]
    readme = ROOT / "README.md"
    text = block(readme.read_text(encoding="utf-8"), "results", "\n".join(lines))
    sweep = OUT / "cache-sweep.md"
    if sweep.exists():
        rows = [ln for ln in sweep.read_text(encoding="utf-8").splitlines() if ln.startswith("|")]
        intro = (
            "Paraphrases and look-alikes matched to their original prompt at each similarity threshold, "
            "with `nomic-embed-text`. The gateway's threshold (0.92) was fixed before this ran."
        )
        text = block(text, "sweep", intro + "\n\n" + "\n".join(rows))
    readme.write_text(text, encoding="utf-8")
    print("README updated.")


if __name__ == "__main__":
    main()
