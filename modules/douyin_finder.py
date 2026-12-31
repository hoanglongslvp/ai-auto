from typing import Any
import httpx
from config import reload_settings
from database import video_exists
from history_store import is_processed


def _already_done(source_id: str) -> bool:
    return is_processed(source_id) or video_exists(source_id)


def _search_via_tikhub(topic: str, api_key: str, count: int = 10) -> list[dict[str, Any]]:
    """
    Tìm video Douyin mới nhất đang hot theo chủ đề qua TikHub API (https://api.tikhub.io).
    publish_time=1 -> trong 1 ngày gần nhất (hoặc 7 ngày nếu ít kết quả).
    sort_type=1 -> sắp xếp theo lượt thích cao nhất (hot nhất).
    """
    url = "https://api.tikhub.io/api/v1/douyin/app/v3/fetch_video_search_result"
    headers = {"Authorization": f"Bearer {api_key}"}
    params = {
        "keyword": topic,
        "count": count,
        "offset": 0,
        "sort_type": "1",      # 1 = nhiều like nhất (hot)
        "publish_time": "1",   # 1 = mới nhất trong 24h; 7 = trong 7 ngày
    }
    with httpx.Client(timeout=30) as client:
        resp = client.get(url, headers=headers, params=params)
        resp.raise_for_status()
        payload = resp.json()

    items: list[dict[str, Any]] = []
    data = payload.get("data", {})
    raw_list = data.get("data", []) if isinstance(data, dict) else []
    for entry in raw_list:
        aweme = entry.get("aweme_info") or entry
        if not isinstance(aweme, dict):
            continue
        aweme_id = str(aweme.get("aweme_id", "")).strip()
        if not aweme_id or _already_done(aweme_id):
            continue

        stats = aweme.get("statistics", {}) or {}
        likes = int(stats.get("digg_count", 0) or 0)
        desc = str(aweme.get("desc", "")).strip()
        author = str((aweme.get("author") or {}).get("nickname", "")).strip()

        # Lấy link MP4 không watermark
        video_obj = aweme.get("video", {}) or {}
        play_urls = (video_obj.get("play_addr") or {}).get("url_list") or []
        direct_url = play_urls[0] if play_urls else ""

        items.append(
            {
                "source_id": aweme_id,
                "source_url": f"https://www.douyin.com/video/{aweme_id}",
                "direct_video_url": direct_url,
                "topic": topic,
                "original_title": desc,
                "author": author,
                "likes": likes,
            }
        )

    items.sort(key=lambda x: x["likes"], reverse=True)
    return items


def _search_via_apify(topic: str, api_token: str, count: int = 10) -> list[dict[str, Any]]:
    """
    Tìm video Douyin theo chủ đề qua Apify Douyin Scraper API.
    """
    actor_url = (
        "https://api.apify.com/v2/acts/natanielsantos~douyin-scraper/"
        f"run-sync-get-dataset-items?token={api_token}"
    )
    body = {
        "searchTermsOrHashtags": [topic],
        "maxItemsPerUrl": count,
        "sortBy": "most_liked",
        "publishTime": "last_day",
    }
    with httpx.Client(timeout=120) as client:
        resp = client.post(actor_url, json=body)
        resp.raise_for_status()
        raw_list = resp.json()

    items: list[dict[str, Any]] = []
    for aweme in raw_list if isinstance(raw_list, list) else []:
        aweme_id = str(aweme.get("id") or aweme.get("aweme_id") or "").strip()
        if not aweme_id or _already_done(aweme_id):
            continue
        likes = int((aweme.get("statistics") or {}).get("diggCount", 0) or aweme.get("likes", 0) or 0)
        direct_url = str(aweme.get("videoUrl") or aweme.get("playUrl") or "").strip()
        items.append(
            {
                "source_id": aweme_id,
                "source_url": str(aweme.get("url") or f"https://www.douyin.com/video/{aweme_id}"),
                "direct_video_url": direct_url,
                "topic": topic,
                "original_title": str(aweme.get("text") or aweme.get("desc") or "").strip(),
                "author": str((aweme.get("authorMeta") or {}).get("name") or aweme.get("author") or "").strip(),
                "likes": likes,
            }
        )

    items.sort(key=lambda x: x["likes"], reverse=True)
    return items


def _has_chinese(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _to_chinese_keyword(topic: str, gemini_api_key: str, gemini_model: str) -> str:
    """Nếu người dùng nhập chủ đề tiếng Việt, tự động đổi sang từ khóa tiếng Trung chuẩn Douyin."""
    if _has_chinese(topic) or not gemini_api_key:
        return topic
    try:
        from google import genai

        client = genai.Client(api_key=gemini_api_key)
        resp = client.models.generate_content(
            model=gemini_model,
            contents=(
                f"Chuyển chủ đề '{topic}' thành 1 từ khóa tìm kiếm tiếng Trung ngắn gọn (2-6 chữ Hán) "
                "phổ biến nhất trên Douyin Trung Quốc. Chỉ trả về đúng từ khóa tiếng Trung, không giải thích."
            ),
        )
        kw = (resp.text or "").strip().splitlines()[0].strip(" \"'。，")
        return kw if kw else topic
    except Exception:
        return topic


def find_trending_douyin_videos(limit: int = 3) -> list[dict[str, Any]]:
    """
    Tìm danh sách video Douyin hot mới nhất theo các chủ đề trong cấu hình .env.
    Ưu tiên phân bổ đều mỗi chủ đề 1 video cho đến khi đủ `limit`.
    """
    settings = reload_settings()
    topics = settings["douyin_topics"]
    tikhub_key = settings["tikhub_api_key"]
    apify_token = settings["apify_api_token"]

    if not tikhub_key and not apify_token:
        raise RuntimeError(
            "Chưa cấu hình TIKHUB_API_KEY hoặc APIFY_API_TOKEN trong file .env để tìm video Douyin tự động. "
            "Bạn vẫn có thể dán trực tiếp link video hoặc tải file MP4 trên giao diện Web Dashboard để xử lý ngay."
        )

    per_topic: list[list[dict[str, Any]]] = []
    for topic in topics:
        zh_topic = _to_chinese_keyword(
            topic, settings["gemini_api_key"], settings["gemini_model"]
        )
        if tikhub_key:
            found = _search_via_tikhub(zh_topic, tikhub_key, count=10)
        else:
            found = _search_via_apify(zh_topic, apify_token, count=10)
        if found:
            per_topic.append(found)

    # Round-robin để mỗi chủ đề đều có video hot nhất trong ngày
    selected: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    idx = 0
    while len(selected) < limit and per_topic:
        progressed = False
        for bucket in per_topic:
            if idx < len(bucket):
                cand = bucket[idx]
                if cand["source_id"] not in seen_ids:
                    selected.append(cand)
                    seen_ids.add(cand["source_id"])
                    progressed = True
                    if len(selected) >= limit:
                        break
        if not progressed:
            break
        idx += 1

    return selected
