from pathlib import Path

import yaml
from pydantic import BaseModel


class ProviderConfig(BaseModel):
    base_url: str
    model: str
    endpoint: str
    api_key: str = "local"
    timeout_sec: int = 120
    max_retries: int = 2
    backoff_sec: float = 3.0
    dimensions: int = 1024


class VideoToPromptConfig(BaseModel):
    python: Path
    script: Path
    timeout_sec: int = 3600


class Settings(BaseModel):
    wiki_root: Path
    guide_screenshots: bool = False
    providers: dict[str, ProviderConfig] = {}
    video_to_prompt: VideoToPromptConfig | None = None


def load_settings(path: Path, wiki_root: Path) -> Settings:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return Settings(
        wiki_root=wiki_root,
        guide_screenshots=bool(data.get("guide_screenshots", False)),
        providers=data.get("providers") or {},
        video_to_prompt=data.get("video_to_prompt"),
    )
