"""Command line: run the gateway, or load-test it."""

from __future__ import annotations

import click


@click.group()
@click.version_option(package_name="llm-gateway")
def cli() -> None:
    """LLM Gateway: routing, semantic cache, budgets and metrics in front of your models."""


@cli.command()
@click.option("--config", "config_path", default="config.yaml", show_default=True, type=click.Path(exists=True))
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=8080, show_default=True)
def serve(config_path: str, host: str, port: int) -> None:
    """Start the gateway. Dashboard at /dashboard, Prometheus metrics at /metrics."""
    import uvicorn

    from .app import create_app
    from .config import load_config

    uvicorn.run(create_app(load_config(config_path)), host=host, port=port, log_level="warning")


@cli.command()
@click.option("--url", default="http://127.0.0.1:8080", show_default=True)
@click.option("--key", default="team-search-key", show_default=True)
@click.option("--workload", default="loadtest/workload.yaml", show_default=True, type=click.Path(exists=True))
@click.option("--label", required=True, help="Name for this run, e.g. baseline or routing+cache.")
@click.option("--model", default="auto", show_default=True, help="Model to request: auto, small or large.")
@click.option("--concurrency", default=4, show_default=True)
@click.option("--out", default="loadtest/results", show_default=True)
def loadtest(url: str, key: str, workload: str, label: str, model: str, concurrency: int, out: str) -> None:
    """Replay the workload against a running gateway and score speed, cost and correctness."""
    import asyncio

    from .loadtest import run

    asyncio.run(run(url, key, workload, label, model, concurrency, out))


@cli.command()
@click.argument("runs", nargs=-1, required=True, type=click.Path(exists=True))
def report(runs: tuple[str, ...]) -> None:
    """Compare saved load-test runs as a markdown table."""
    from .loadtest import report as make_report

    click.echo(make_report(list(runs)))


@cli.command("cache-sweep")
@click.option("--workload", default="loadtest/workload.yaml", show_default=True, type=click.Path(exists=True))
@click.option("--embed-model", default="nomic-embed-text", show_default=True)
@click.option("--embed-url", default="http://localhost:11434", show_default=True)
@click.option("--out", default="loadtest/results/cache-sweep.json", show_default=True)
def cache_sweep(workload: str, embed_model: str, embed_url: str, out: str) -> None:
    """How many paraphrases vs look-alike prompts each similarity threshold would match."""
    import asyncio
    import json
    from pathlib import Path

    from .loadtest import sweep
    from .providers import OllamaEmbedder

    thresholds = [0.80, 0.85, 0.88, 0.90, 0.92, 0.94, 0.96]
    result = asyncio.run(sweep(OllamaEmbedder(embed_model, embed_url), workload, thresholds))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(result, indent=2), encoding="utf-8")
    click.echo("| Threshold | Paraphrases matched | Look-alikes wrongly matched |")
    click.echo("|---|---|---|")
    for row in result["table"]:
        click.echo(
            f"| {row['threshold']:.2f} | {row['paraphrases_hit']}/{row['paraphrases']} | "
            f"{row['near_misses_wrongly_hit']}/{row['near_misses']} |"
        )
    click.echo(f"\nSaved {out}")


if __name__ == "__main__":
    cli()
