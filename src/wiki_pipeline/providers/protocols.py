from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from wiki_pipeline.extract.sections import Cue


class ASR(Protocol):
    def transcribe(self, path: Path) -> list[Cue]: ...


class Vision(Protocol):
    def caption(self, image: Path, prompt: str) -> str: ...

    def ocr(self, image: Path) -> str: ...


class Embedding(Protocol):
    def embed_text(self, text: str) -> list[float]: ...

    def embed_video(self, path: Path) -> list[float]: ...


class LLM(Protocol):
    def complete(self, prompt: str) -> str: ...


class OmniASR(Protocol):
    def transcribe_windows(self, windows: Sequence[Path]) -> list[str]: ...
