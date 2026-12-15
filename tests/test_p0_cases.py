import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "tests" / "fixtures" / "p0-cases.json"
STATUSES = {"ready", "candidate", "pending"}


def load_cases() -> list[dict]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["cases"]


def test_p0_case_ids_are_unique_and_complete():
    cases = load_cases()
    ids = [case["id"] for case in cases]
    assert len(ids) == len(set(ids))
    for case in cases:
        assert case["type"]
        assert "subtype" in case
        assert case["status"] in STATUSES


def test_ready_p0_paths_exist():
    for case in load_cases():
        if case["status"] != "ready":
            continue
        assert Path(case["path"]).is_absolute() or (ROOT / case["path"]).exists()
        if case["path"].startswith("/"):
            assert Path(case["path"]).exists()
