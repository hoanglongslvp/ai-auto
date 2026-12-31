import json
from datetime import datetime
from pathlib import Path
from typing import Any
from config import DATA_DIR

HISTORY_PATH = DATA_DIR / "history.json"


def load_history() -> dict[str, Any]:
    if not HISTORY_PATH.exists():
        return {"processed_ids": [], "records": []}
    try:
        return json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"processed_ids": [], "records": []}


def save_history(data: dict[str, Any]) -> None:
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def is_processed(source_id: str) -> bool:
    data = load_history()
    return source_id in set(data.get("processed_ids", []))


def count_today() -> int:
    today = datetime.now().strftime("%Y-%m-%d")
    data = load_history()
    return sum(
        1
        for r in data.get("records", [])
        if str(r.get("date", "")).startswith(today) and r.get("status") in ("ready", "published")
    )


def record_video(record: dict[str, Any]) -> None:
    data = load_history()
    sid = str(record.get("source_id", "")).strip()
    if sid and sid not in data["processed_ids"]:
        data["processed_ids"].append(sid)
    record["date"] = datetime.now().isoformat(timespec="seconds")
    data["records"].append(record)
    # Giữ lịch sử gọn (tối đa 500 bản ghi gần nhất)
    data["records"] = data["records"][-500:]
    save_history(data)
