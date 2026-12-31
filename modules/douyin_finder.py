from typing import Any
import httpx
from config import reload_settings
from database import video_exists
from history_store import is_processed


def _already_done(source_id: str) -> bool:
    if is_processed(source_id):
        return True
    try:
        return video_exists(source_id)
    except Exception:
        return False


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


def _search_via_apify(topic: str, api_token: str, count: int = 8) -> list[dict[str, Any]]:
    """
    Tìm video Douyin hot mới nhất (ưu tiên 3-5 phút) bằng Apify Free Plan ($5/tháng):
    - Chính: memo23~douyin-scraper (~$0.018/lần, nhanh ~10s, có videoUrls không logo)
    - Dự phòng: socialdatax~socialdatax-douyin-data-api
    """
    items: list[dict[str, Any]] = []

    # 1. Nguồn chính: memo23~douyin-scraper
    try:
        actor_url = (
            "https://api.apify.com/v2/acts/memo23~douyin-scraper/"
            f"run-sync-get-dataset-items?token={api_token}"
        )
        body = {
            "searchKeywords": [topic],
            "maxResultsPerSearch": count,
            "searchSort": "most_liked",
            "searchPublishTime": "one_week",
            "searchDuration": "one_to_five",
        }
        with httpx.Client(timeout=180) as client:
            resp = client.post(actor_url, json=body)
            resp.raise_for_status()
            raw_list = resp.json()

        for aweme in raw_list if isinstance(raw_list, list) else []:
            if aweme.get("isImagePost") or (aweme.get("type") and aweme.get("type") != "video"):
                continue
            aweme_id = str(aweme.get("awemeId") or aweme.get("id") or "").strip()
            if not aweme_id or _already_done(aweme_id):
                continue
            video_urls = aweme.get("videoUrls") or aweme.get("downloadUrls") or []
            direct_url = str(video_urls[0]).strip() if video_urls else ""
            if not direct_url:
                continue
            duration_ms = int(aweme.get("duration") or (aweme.get("videoMeta") or {}).get("duration") or 0)
            likes = int(aweme.get("likes") or 0)
            items.append(
                {
                    "source_id": aweme_id,
                    "source_url": str(aweme.get("url") or f"https://www.douyin.com/video/{aweme_id}"),
                    "direct_video_url": direct_url,
                    "topic": topic,
                    "original_title": str(aweme.get("description") or "").strip(),
                    "author": str(aweme.get("authorName") or "").strip(),
                    "likes": likes,
                    "duration_sec": round(duration_ms / 1000.0, 1),
                }
            )
    except Exception:
        items = []

    # 2. Dự phòng: socialdatax~socialdatax-douyin-data-api
    if not items:
        actor_url = (
            "https://api.apify.com/v2/acts/socialdatax~socialdatax-douyin-data-api/"
            f"run-sync-get-dataset-items?token={api_token}"
        )
        body = {
            "operation": "search_videos",
            "keyword": topic,
            "sort_type": "like_count_descending",
            "publish_time_range": "week",
            "duration_range": "one_to_five_minutes",
            "content_type": "video",
            "max_items": count,
        }
        with httpx.Client(timeout=180) as client:
            resp = client.post(actor_url, json=body)
            resp.raise_for_status()
            raw_list = resp.json()

        for aweme in raw_list if isinstance(raw_list, list) else []:
            aweme_id = str(aweme.get("aweme_id") or "").strip()
            if not aweme_id or _already_done(aweme_id):
                continue
            direct_url = str(aweme.get("video_play_url") or "").strip()
            if not direct_url:
                continue
            duration_ms = int(aweme.get("video_duration_ms") or 0)
            likes = int(aweme.get("like_count") or 0)
            items.append(
                {
                    "source_id": aweme_id,
                    "source_url": f"https://www.douyin.com/video/{aweme_id}",
                    "direct_video_url": direct_url,
                    "topic": topic,
                    "original_title": str(aweme.get("description") or "").strip(),
                    "author": str(aweme.get("author_nickname") or "").strip(),
                    "likes": likes,
                    "duration_sec": round(duration_ms / 1000.0, 1),
                }
            )

    # Ưu tiên video dài 2.5 - 5 phút (150s - 320s), rồi mới đến lượt thích cao nhất
    items.sort(
        key=lambda x: (1 if 150 <= x["duration_sec"] <= 320 else 0, x["likes"]),
        reverse=True,
    )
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


def find_trending_douyin_videos(limit: int = 3, topic_index: int | None = None) -> list[dict[str, Any]]:
    """
    Tìm danh sách video Douyin hot mới nhất theo các chủ đề trong cấu hình .env.
    Nếu truyền `topic_index`, chỉ quét 1 chủ đề xoay vòng (tiết kiệm 3x credit Apify).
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

    if topic_index is not None and topics:
        active_topics = [topics[topic_index % len(topics)]]
    else:
        active_topics = topics

    per_topic: list[list[dict[str, Any]]] = []
    for topic in active_topics:
        zh_topic = _to_chinese_keyword(
            topic, settings["gemini_api_key"], settings["gemini_model"]
        )
        if tikhub_key:
            found = _search_via_tikhub(zh_topic, tikhub_key, count=10)
        else:
            found = _search_via_apify(zh_topic, apify_token, count=max(5, limit * 2))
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
