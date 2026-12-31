from pathlib import Path
import httpx
from config import reload_settings


def publish_to_facebook_reels(video_path: Path, description: str) -> str:
    """
    Đăng video lên Facebook Fanpage Reels thông qua Facebook Graph API (3 bước chính thống).
    Trả về video_id trên Facebook.
    """
    settings = reload_settings()
    page_id = settings["fb_page_id"]
    token = settings["fb_page_access_token"]
    if not page_id or not token:
        raise RuntimeError("Chưa cấu hình FB_PAGE_ID hoặc FB_PAGE_ACCESS_TOKEN trong file .env.")

    graph_base = f"https://graph.facebook.com/v21.0/{page_id}/video_reels"
    file_bytes = video_path.read_bytes()
    file_size = len(file_bytes)

    with httpx.Client(timeout=180) as client:
        # Bước 1: Khởi tạo phiên upload
        r1 = client.post(
            graph_base,
            params={"upload_phase": "start", "access_token": token},
        )
        r1.raise_for_status()
        start_data = r1.json()
        video_id = start_data["video_id"]
        upload_url = start_data["upload_url"]

        # Bước 2: Upload binary file lên rupload.facebook.com
        r2 = client.post(
            upload_url,
            headers={
                "Authorization": f"OAuth {token}",
                "offset": "0",
                "file_size": str(file_size),
            },
            content=file_bytes,
        )
        r2.raise_for_status()

        # Bước 3: Hoàn tất & công khai Reels
        r3 = client.post(
            graph_base,
            params={
                "upload_phase": "finish",
                "video_id": video_id,
                "video_state": "PUBLISHED",
                "description": description,
                "access_token": token,
            },
        )
        r3.raise_for_status()
        return str(video_id)


def publish_to_tiktok(video_path: Path, title: str, description: str) -> str:
    """
    Đăng video lên TikTok:
    - Ưu tiên TikTok Content Posting API (Inbox/Draft upload an toàn, hoặc Direct Post)
    - Hoặc gửi sang Webhook (Postiz / Upload-Post / n8n) nếu cấu hình TIKTOK_WEBHOOK_URL.
    """
    settings = reload_settings()
    token = settings["tiktok_access_token"]
    webhook_url = settings["tiktok_webhook_url"]

    if token:
        file_bytes = video_path.read_bytes()
        file_size = len(file_bytes)
        init_url = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json; charset=UTF-8",
        }
        payload = {
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": file_size,
                "chunk_size": file_size,
                "total_chunk_count": 1,
            }
        }
        with httpx.Client(timeout=180) as client:
            r1 = client.post(init_url, headers=headers, json=payload)
            r1.raise_for_status()
            data = r1.json().get("data", {})
            publish_id = data["publish_id"]
            upload_url = data["upload_url"]

            r2 = client.put(
                upload_url,
                headers={
                    "Content-Type": "video/mp4",
                    "Content-Range": f"bytes 0-{file_size - 1}/{file_size}",
                },
                content=file_bytes,
            )
            r2.raise_for_status()
            return str(publish_id)

    if webhook_url:
        with httpx.Client(timeout=180) as client:
            with open(video_path, "rb") as f:
                resp = client.post(
                    webhook_url,
                    data={"title": title, "description": description},
                    files={"video": (video_path.name, f, "video/mp4")},
                )
            resp.raise_for_status()
            return resp.text[:120] or "webhook_sent"

    raise RuntimeError(
        "Chưa cấu hình TIKTOK_ACCESS_TOKEN hoặc TIKTOK_WEBHOOK_URL trong file .env."
    )
