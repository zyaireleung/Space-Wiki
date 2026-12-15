from types import SimpleNamespace

from typer.testing import CliRunner

import wiki_pipeline.cli as cli
from wiki_pipeline.config import load_settings

runner = CliRunner()


def test_help_only_exposes_run():
    result = runner.invoke(cli.app, ["--help"])
    assert result.exit_code == 0
    assert "run" in result.output
    for name in ("ingest", "probe", "meta", "extract", "task", "index"):
        assert f" {name} " not in result.output


def test_run_rejects_missing_config(tmp_path):
    result = runner.invoke(
        cli.app,
        [
            "run",
            str(tmp_path / "demo.mp4"),
            "--root",
            str(tmp_path / "wiki"),
            "--config",
            str(tmp_path / "missing.yaml"),
        ],
    )
    assert result.exit_code == 2
    assert "provider config not found" in result.output


def test_run_calls_pipeline_once(tmp_path, monkeypatch):
    config = tmp_path / "providers.yaml"
    config.write_text("providers: {}\n", encoding="utf-8")
    calls = []

    monkeypatch.setattr(cli, "build_providers", lambda settings: "providers")

    def fake_run(job, settings, providers, probe_fn, timeline_fn=None):
        calls.append((job.source, settings.wiki_root, providers, job.subtype))
        return SimpleNamespace(
            task_id="task-test",
            meta_path=tmp_path / "meta.md",
            task_path=tmp_path / "task.md",
        )

    monkeypatch.setattr(cli, "run_job", fake_run)
    video = tmp_path / "demo.mp4"
    result = runner.invoke(
        cli.app,
        [
            "run",
            str(video),
            "--subtype",
            "Guide",
            "--root",
            str(tmp_path / "wiki"),
            "--config",
            str(config),
        ],
    )
    assert result.exit_code == 0, result.output
    assert calls == [(video, tmp_path / "wiki", "providers", "Guide")]
    assert "task=task-test" in result.output


def test_load_settings_reads_video_to_prompt(tmp_path):
    config = tmp_path / "providers.yaml"
    config.write_text(
        "providers: {}\n"
        "video_to_prompt:\n"
        "  python: /opt/python\n"
        "  script: /opt/analyze.py\n",
        encoding="utf-8",
    )
    settings = load_settings(config, wiki_root=tmp_path / "wiki")
    assert settings.video_to_prompt is not None
    assert settings.video_to_prompt.python.name == "python"
    assert settings.video_to_prompt.timeout_sec == 3600
