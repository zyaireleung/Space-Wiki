from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from wiki_pipeline.extract.keyframe import (
    SceneFrame,
    candidate_window,
    choose_keyframe,
    first_sentences,
    rank_frames,
    scan_indices,
)


def make_image(path: Path, checker: bool = True) -> Path:
    size = 96
    values = np.indices((size, size)).sum(axis=0) % 2 * 255 if checker else np.zeros(
        (size, size)
    )
    Image.fromarray(values.astype("uint8")).save(path)
    return path


def test_candidate_window_matches_short_and_long_scenes():
    assert candidate_window(0.4) == pytest.approx((0.1, 0.3))
    assert candidate_window(0.6) == pytest.approx((0.15, 0.45))
    assert candidate_window(2.0) == (0.4, 2.0)


def test_scan_indices_uses_six_frame_minimum():
    assert scan_indices(12) == [0, 6]
    assert scan_indices(24) == [0, 6, 12, 18]
    assert scan_indices(4) == [0]


def test_first_sentences_keeps_limit():
    assert first_sentences("一。二！三？四。五。", 4) == "一。二！三？四。"


def test_rank_prefers_sharp_frame(tmp_path):
    flat = SceneFrame(0, 0, make_image(tmp_path / "flat.png", checker=False))
    sharp = SceneFrame(1, 1, make_image(tmp_path / "sharp.png", checker=True))
    assert rank_frames([flat, sharp])[0].index == 1


def test_choose_keyframe_stops_on_first_confirmation(tmp_path):
    frames = [
        SceneFrame(index, index / 30, make_image(tmp_path / f"{index}.png"))
        for index in range(8)
    ]
    calls = []

    def confirm(path, query):
        calls.append(path.name)
        return path.name == "2.png"

    pick = choose_keyframe(frames, "画面描述", confirm)
    assert pick is not None
    assert pick.frame.index == 2
    assert pick.confirmed is True
    assert calls[-1] == "2.png"


def test_choose_keyframe_returns_none_when_no_content(tmp_path):
    frames = [
        SceneFrame(index, index / 30, make_image(tmp_path / f"{index}.png"))
        for index in range(4)
    ]
    pick = choose_keyframe(frames, "画面描述", lambda path, query: False)
    assert pick is None
