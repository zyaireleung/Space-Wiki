import json

import httpx
import pytest

from wiki_pipeline.config import ProviderConfig, Settings
from wiki_pipeline.providers.factory import build_providers
import wiki_pipeline.providers.http as http
from wiki_pipeline.providers.http import ASRClient, EmbeddingClient, LLMClient, VisionClient


def config(endpoint: str, model: str = "m", retries: int = 2) -> ProviderConfig:
    return ProviderConfig(
        base_url="http://test/v1",
        model=model,
        endpoint=endpoint,
        api_key="asdf",
        max_retries=retries,
        backoff_sec=0,
    )


def test_asr_uploads_multipart_and_returns_cues(tmp_path, monkeypatch):
    audio = tmp_path / "demo.mp3"
    audio.write_bytes(b"audio")
    seen = {}
    monkeypatch.setattr(
        http, "_extract_wav", lambda source, dest: dest.write_bytes(b"wav")
    )

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["type"] = request.headers["content-type"]
        seen["body"] = request.content
        return httpx.Response(
            200,
            json={
                "text": "hi",
                "segments": [
                    {"start": 0.0, "end": 1.5, "text": " 你好 "},
                    {"start": 1.5, "end": 3.0, "text": "世界"},
                ],
            },
        )

    client = ASRClient(config("/audio/transcriptions"), transport=httpx.MockTransport(handler))
    cues = client.transcribe(audio)
    assert seen["path"] == "/v1/audio/transcriptions"
    assert "multipart/form-data" in seen["type"]
    assert [cue.text for cue in cues] == ["你好", "世界"]


def test_asr_drops_empty_segments(tmp_path, monkeypatch):
    audio = tmp_path / "demo.mp3"
    audio.write_bytes(b"audio")
    monkeypatch.setattr(
        http, "_extract_wav", lambda source, dest: dest.write_bytes(b"wav")
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"segments": [{"start": 0, "end": 6, "text": " "}]},
        )

    client = ASRClient(config("/audio/transcriptions"), transport=httpx.MockTransport(handler))
    assert client.transcribe(audio) == []


def test_vision_sends_data_url_and_reads_text(tmp_path):
    image = tmp_path / "frame.png"
    image.write_bytes(b"\x89PNG\r\n")
    payloads = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "画面"}}]})

    client = VisionClient(config("/chat/completions"), transport=httpx.MockTransport(handler))
    assert client.caption(image, "描述") == "画面"
    content = payloads[0]["messages"][0]["content"]
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_vision_ocr_uses_terse_prompt_and_drops_none(tmp_path):
    image = tmp_path / "frame.png"
    image.write_bytes(b"\x89PNG\r\n")
    payloads = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "None of the choices provided."}}]},
        )

    client = VisionClient(config("/chat/completions"), transport=httpx.MockTransport(handler))
    assert client.ocr(image) == ""
    assert payloads[0]["messages"][0]["content"][0]["text"] == 'JSON: {"text": ""} if no text'


def test_vision_ocr_parses_json_text(tmp_path):
    image = tmp_path / "frame.png"
    image.write_bytes(b"\x89PNG\r\n")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": '```json\n{"text":"HELLO 123"}\n```'}}
                ]
            },
        )

    client = VisionClient(config("/chat/completions"), transport=httpx.MockTransport(handler))
    assert client.ocr(image) == "HELLO 123"


def test_embedding_reads_vector():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2]}]})

    client = EmbeddingClient(config("/embeddings"), transport=httpx.MockTransport(handler))
    assert client.embed_text("hello") == [0.1, 0.2]
    assert seen["dimensions"] == 1024


def test_llm_reads_choices():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    client = LLMClient(config("/chat/completions"), transport=httpx.MockTransport(handler))
    assert client.complete("hello") == "ok"


def test_retries_until_success():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(500, json={"error": "boom"})
        return httpx.Response(200, json={"data": [{"embedding": [1.0]}]})

    client = EmbeddingClient(config("/embeddings"), transport=httpx.MockTransport(handler))
    assert client.embed_text("x") == [1.0]
    assert len(calls) == 3


def test_gives_up_after_max_retries():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(500, json={"error": "boom"})

    client = EmbeddingClient(config("/embeddings"), transport=httpx.MockTransport(handler))
    with pytest.raises(httpx.HTTPStatusError):
        client.embed_text("x")
    assert len(calls) == 3


def test_factory_requires_all_four_providers(tmp_path):
    settings = Settings(
        wiki_root=tmp_path,
        providers={"asr": config("/audio/transcriptions")},
    )
    with pytest.raises(ValueError, match="missing providers"):
        build_providers(settings)


def test_embed_video_sends_frames_and_averages(tmp_path, monkeypatch):
    monkeypatch.setattr(http, "_sample_frames", lambda path: [b"a", b"b"])
    payloads = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "data": [
                    {"embedding": [1.0, 0.0]},
                    {"embedding": [0.0, 1.0]},
                ]
            },
        )

    client = EmbeddingClient(config("/embeddings"), transport=httpx.MockTransport(handler))
    vector = client.embed_video(tmp_path / "demo.mp4")
    assert len(payloads[0]["input"]) == 2
    assert payloads[0]["input"][0]["type"] == "image_url"
    assert payloads[0]["dimensions"] == 1024
    assert vector == pytest.approx([0.70710678, 0.70710678])


def test_embed_video_falls_back_to_text(tmp_path, monkeypatch):
    monkeypatch.setattr(http, "_sample_frames", lambda path: [])
    payloads = []

    def handler(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={"data": [{"embedding": [1.0]}]})

    client = EmbeddingClient(config("/embeddings"), transport=httpx.MockTransport(handler))
    assert client.embed_video(tmp_path / "demo.mp4") == [1.0]
    assert payloads[0]["input"] == "video demo.mp4"
