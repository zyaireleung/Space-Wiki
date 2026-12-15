from dataclasses import dataclass

from wiki_pipeline.config import Settings
from wiki_pipeline.providers.http import ASRClient, EmbeddingClient, LLMClient, VisionClient
from wiki_pipeline.providers.omni_asr import OmniAsrClient
from wiki_pipeline.providers.protocols import OmniASR

REQUIRED = ("asr", "vision", "embedding", "llm")


@dataclass
class Providers:
    asr: ASRClient
    vision: VisionClient
    embedding: EmbeddingClient
    llm: LLMClient
    omni_asr: OmniASR | None = None


def build_providers(settings: Settings, transport=None) -> Providers:
    missing = [name for name in REQUIRED if name not in settings.providers]
    if missing:
        raise ValueError("missing providers: " + ", ".join(missing))
    clients = {
        name: {
            "asr": ASRClient,
            "vision": VisionClient,
            "embedding": EmbeddingClient,
            "llm": LLMClient,
        }[name](settings.providers[name], transport=transport)
        for name in REQUIRED
    }
    omni_asr = (
        OmniAsrClient(settings.omni_asr)
        if settings.omni_asr is not None
        else None
    )
    return Providers(**clients, omni_asr=omni_asr)
