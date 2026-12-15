import base64
import json
import math
import subprocess
import tempfile
import time
from pathlib import Path

import httpx

from wiki_pipeline.config import ProviderConfig
from wiki_pipeline.extract.sections import Cue


class HttpProvider:
    def __init__(self, config: ProviderConfig, transport: httpx.BaseTransport | None = None):
        self.config = config
        self.client = httpx.Client(
            base_url=config.base_url.rstrip("/") + "/",
            timeout=config.timeout_sec,
            transport=transport,
        )

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.config.api_key}"}

    def _request(self, method: str, **kwargs):
        last_error: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            try:
                response = self.client.request(
                    method,
                    self.config.endpoint.lstrip("/"),
                    headers=self._headers(),
                    **kwargs,
                )
                response.raise_for_status()
                return response.json()
            except Exception as error:
                last_error = error
                if attempt < self.config.max_retries:
                    time.sleep(self.config.backoff_sec * (2**attempt))
        raise last_error


class ASRClient(HttpProvider):
    def transcribe(self, path: Path) -> list[Cue]:
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "audio.wav"
            _extract_wav(Path(path), wav)
            with wav.open("rb") as handle:
                data = self._request(
                    "POST",
                    files={"file": ("audio.wav", handle, "audio/wav")},
                    data={
                        "model": self.config.model,
                        "response_format": "verbose_json",
                    },
                )
        cues = [
            Cue(float(item["start"]), float(item["end"]), item["text"].strip())
            for item in data.get("segments", [])
        ]
        return [cue for cue in cues if cue.text]


def _extract_wav(source: Path, dest: Path) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(dest),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


class VisionClient(HttpProvider):
    @staticmethod
    def _data_url(image: Path) -> str:
        encoded = base64.b64encode(Path(image).read_bytes()).decode("ascii")
        return f"data:image/png;base64,{encoded}"

    def _chat(self, image: Path, prompt: str) -> str:
        data = self._request(
            "POST",
            json={
                "model": self.config.model,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {"url": self._data_url(image)},
                            },
                        ],
                    }
                ],
            },
        )
        return data["choices"][0]["message"]["content"].strip()

    def caption(self, image: Path, prompt: str) -> str:
        return self._chat(image, prompt)

    def ocr(self, image: Path) -> str:
        text = self._chat(image, 'JSON: {"text": ""} if no text')
        normalized = text.strip().rstrip("。.").lower()
        if normalized.startswith("none"):
            return ""
        stripped = text.strip()
        if stripped.startswith("```"):
            stripped = stripped.strip("`")
            stripped = stripped.removeprefix("json").strip()
        try:
            return str(json.loads(stripped).get("text", "")).strip()
        except (json.JSONDecodeError, AttributeError):
            return text


class EmbeddingClient(HttpProvider):
    def embed_text(self, text: str) -> list[float]:
        data = self._request(
            "POST",
            json={
                "model": self.config.model,
                "input": text,
                "dimensions": self.config.dimensions,
            },
        )
        return [float(value) for value in data["data"][0]["embedding"]]

    def embed_video(self, path: Path) -> list[float]:
        frames = _sample_frames(Path(path))
        if not frames:
            return self.embed_text(f"video {Path(path).name}")
        items = [
            {
                "type": "image_url",
                "image_url": {
                    "url": "data:image/png;base64,"
                    + base64.b64encode(frame).decode("ascii")
                },
            }
            for frame in frames
        ]
        data = self._request(
            "POST",
            json={
                "model": self.config.model,
                "input": items,
                "dimensions": self.config.dimensions,
            },
        )
        vectors = [
            [float(value) for value in item["embedding"]]
            for item in data["data"]
        ]
        averaged = [
            sum(column) / len(vectors) for column in zip(*vectors)
        ]
        norm = math.sqrt(sum(value * value for value in averaged)) or 1.0
        return [value / norm for value in averaged]

    def embed_image(self, path: Path) -> list[float]:
        data = self._request(
            "POST",
            json={
                "model": self.config.model,
                "input": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": VisionClient._data_url(Path(path)),
                        },
                    }
                ],
                "dimensions": self.config.dimensions,
            },
        )
        return [float(value) for value in data["data"][0]["embedding"]]


def _sample_frames(path: Path, count: int = 3) -> list[bytes]:
    try:
        duration = float(
            subprocess.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "csv=p=0",
                    str(path),
                ],
                timeout=30,
            )
            .decode()
            .strip()
            or 0
        )
    except Exception:
        return []
    if duration <= 0:
        return []

    frames = []
    for index in range(count):
        seconds = duration * (index + 0.5) / count
        result = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                f"{seconds:.3f}",
                "-i",
                str(path),
                "-frames:v",
                "1",
                "-vf",
                "scale='min(1024,iw)':-2",
                "-f",
                "image2pipe",
                "-vcodec",
                "png",
                "-",
            ],
            capture_output=True,
            timeout=60,
        )
        if result.returncode == 0 and result.stdout:
            frames.append(result.stdout)
    return frames


class LLMClient(HttpProvider):
    def complete(self, prompt: str) -> str:
        data = self._request(
            "POST",
            json={
                "model": self.config.model,
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        return data["choices"][0]["message"]["content"].strip()
