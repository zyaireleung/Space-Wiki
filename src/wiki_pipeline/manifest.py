import json
from pathlib import Path


class Manifest:
    def __init__(self, path: Path):
        self.path = path

    def append(self, entry: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def find_task(self, bundle_key: str) -> str | None:
        if not self.path.exists():
            return None
        for line in self.path.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            if entry.get("kind") == "task" and entry.get("bundle_key") == bundle_key:
                return entry["task_id"]
        return None


class CounterStore:
    def __init__(self, path: Path):
        self.path = path

    def peek_task_id(self) -> str:
        data = {}
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
        value = int(data.get("task", 0)) + 1
        return f"task-{value:06d}"
