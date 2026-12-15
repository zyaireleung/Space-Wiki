from collections.abc import Callable
from typing import Any

from wiki_pipeline.models import Job

Handler = Callable[..., Any]


class HandlerRegistry:
    def __init__(self) -> None:
        self._handlers: dict[str, Handler] = {}

    def register(self, type_name: str, handler: Handler) -> None:
        if type_name in self._handlers:
            raise ValueError(f"handler already registered: {type_name}")
        self._handlers[type_name] = handler

    def resolve(self, type_name: str) -> Handler:
        try:
            return self._handlers[type_name]
        except KeyError as exc:
            raise ValueError(f"unsupported raw type: {type_name}") from exc

    def types(self) -> tuple[str, ...]:
        return tuple(sorted(self._handlers))


def _video(job: Job, settings, providers, probe_fn, timeline_fn=None):
    from wiki_pipeline.pipeline import run_video

    return run_video(
        job.source,
        settings,
        providers,
        job.subtype,
        probe_fn,
        timeline_fn=timeline_fn,
    )


def _not_implemented(job: Job, settings, providers, probe_fn, timeline_fn=None):
    raise NotImplementedError(f"{job.type} handler is not implemented yet")


registry = HandlerRegistry()
registry.register("Video", _video)
for _type in ("Audio", "Image", "Document", "Subtitle"):
    registry.register(_type, _not_implemented)


def run_job(
    job: Job,
    settings: Any,
    providers: Any,
    probe_fn: Any,
    timeline_fn: Any = None,
) -> Any:
    return registry.resolve(job.type)(job, settings, providers, probe_fn, timeline_fn)
