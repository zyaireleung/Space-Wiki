from pathlib import Path

import typer

from wiki_pipeline.config import load_settings
from wiki_pipeline.extract.timeline import run_video_to_prompt
from wiki_pipeline.handlers import run_job
from wiki_pipeline.models import Job
from wiki_pipeline.probe import probe_video
from wiki_pipeline.providers.factory import build_providers

app = typer.Typer(no_args_is_help=True)


@app.callback()
def _root() -> None:
    """Force Typer to keep `run` as a subcommand."""


@app.command()
def run(
    path: Path,
    raw_type: str = typer.Option("Video", "--type"),
    subtype: str = "",
    root: Path = Path("wiki"),
    config: Path = Path("providers.yaml"),
) -> None:
    """Ingest one raw and write meta, task, vectors, indexes."""
    if not config.exists():
        raise typer.BadParameter(f"provider config not found: {config}")
    settings = load_settings(config, wiki_root=root)
    job = Job(source=path, type=raw_type, subtype=subtype or None)
    timeline_fn = None
    prompt = settings.video_to_prompt
    if prompt is not None:

        def timeline_fn(video, config=prompt):
            return run_video_to_prompt(
                video, config.python, config.script, config.timeout_sec
            )

    result = run_job(
        job, settings, build_providers(settings), probe_video, timeline_fn
    )
    typer.echo(
        f"task={result.task_id} meta={result.meta_path} task_file={result.task_path}"
    )


def main() -> None:
    app()


if __name__ == "__main__":
    main()
