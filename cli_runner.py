"""
Entrypoint chạy hoàn toàn tự động 100% trên GitHub Actions (không cần bật máy tính).
Mỗi lần chạy (theo lịch 3 lần/ngày) sẽ:
1. Kiểm tra hạn mức video trong ngày (DAILY_VIDEO_LIMIT)
2. Tìm video Douyin hot mới nhất theo chủ đề (bỏ qua video đã có trong data/history.json)
3. Tải video không watermark
4. Dùng Gemini API miễn phí tách lời tiếng Trung + dịch tiếng Việt + viết caption/hashtag (1 bước)
5. Tạo giọng đọc tiếng Việt miễn phí (edge-tts / gTTS) + trộn giữ nguyên 25% tiếng gốc + gắn phụ đề
6. Tự động đăng thẳng lên Facebook Reels và TikTok
7. Lưu lịch sử vào data/history.json để không bao giờ đăng trùng
"""
import argparse
import logging
import os
import sys
from pathlib import Path
from config import reload_settings
from history_store import count_today, record_video
from modules.ai_oneshot import transcribe_and_translate_oneshot
from modules.douyin_finder import find_trending_douyin_videos
from modules.downloader import download_video
from modules.dubber import dub_and_mix_video
from modules.publisher import publish_to_facebook_reels, publish_to_tiktok

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("cloud_agent")


def run_once(max_videos_this_run: int = 1, dry_run: bool = False) -> int:
    settings = reload_settings()
    daily_limit = settings["daily_video_limit"]
    done_today = count_today()
    remaining_today = max(0, daily_limit - done_today)

    if remaining_today == 0:
        logger.info("Đã hoàn thành đủ %d/%d video hôm nay. Kết thúc.", done_today, daily_limit)
        return 0

    target_count = min(max_videos_this_run, remaining_today)
    logger.info(
        "Bắt đầu phiên tự động: cần xử lý %d video (đã xong %d/%d hôm nay).",
        target_count,
        done_today,
        daily_limit,
    )

    topic_idx = done_today if target_count == 1 else None
    candidates = find_trending_douyin_videos(limit=target_count * 3, topic_index=topic_idx)
    if not candidates:
        logger.warning("Không tìm thấy video Douyin mới nào phù hợp.")
        return 0

    success_count = 0
    for item in candidates:
        if success_count >= target_count:
            break

        sid = item["source_id"]
        job_id = f"dy_{sid}"
        logger.info("=== Xử lý video %s (%s) ===", sid, item.get("topic", ""))

        try:
            # 1. Tải video
            raw_path = download_video(
                source_url=item["source_url"],
                source_id=job_id,
                direct_video_url=item.get("direct_video_url", ""),
            )

            # 2. Tách lời + Dịch tiếng Việt + Viết caption (1 lần gọi Gemini miễn phí)
            ai_res = transcribe_and_translate_oneshot(
                video_path=raw_path,
                job_id=job_id,
                original_title=item.get("original_title", ""),
                topic=item.get("topic", ""),
            )
            vi_segments = ai_res["segments"]
            vi_title = ai_res.get("vi_title", "")
            vi_caption = ai_res.get("vi_caption", "")
            vi_hashtags = ai_res.get("vi_hashtags", "")

            # 3. Lồng tiếng Việt + giữ nguyên tiếng gốc + gắn phụ đề
            out_path = dub_and_mix_video(raw_path, vi_segments, job_id=job_id)
            logger.info("Đã xuất video thành phẩm: %s", out_path)

            # 4. Tự động đăng Facebook Reels & TikTok
            full_desc = "\n".join(p for p in [vi_title, vi_caption, vi_hashtags] if p)
            fb_id = ""
            tt_id = ""
            pub_errors: list[str] = []

            if not dry_run:
                if settings["fb_page_id"] and settings["fb_page_access_token"]:
                    try:
                        fb_id = publish_to_facebook_reels(out_path, full_desc)
                        logger.info("[OK] Đã đăng Facebook Reels: %s", fb_id)
                    except Exception as e:
                        logger.error("[LỖI] Đăng Facebook thất bại: %s", e)
                        pub_errors.append(f"FB: {e}")
                else:
                    logger.info("Bỏ qua Facebook (chưa cấu hình FB_PAGE_ID/FB_PAGE_ACCESS_TOKEN).")

                if settings["tiktok_access_token"] or settings["tiktok_webhook_url"]:
                    try:
                        tt_id = publish_to_tiktok(out_path, vi_title, full_desc)
                        logger.info("[OK] Đã đăng TikTok: %s", tt_id)
                    except Exception as e:
                        logger.error("[LỖI] Đăng TikTok thất bại: %s", e)
                        pub_errors.append(f"TikTok: {e}")
                else:
                    logger.info("Bỏ qua TikTok (chưa cấu hình TIKTOK_ACCESS_TOKEN/TIKTOK_WEBHOOK_URL).")

            status = "published" if (fb_id or tt_id) else "ready"
            record_video(
                {
                    "source_id": sid,
                    "source_url": item["source_url"],
                    "topic": item.get("topic", ""),
                    "vi_title": vi_title,
                    "output_file": out_path.name,
                    "fb_post_id": fb_id,
                    "tiktok_post_id": tt_id,
                    "status": status,
                    "errors": " | ".join(pub_errors),
                }
            )
            success_count += 1

        except Exception as exc:
            logger.exception("Lỗi khi xử lý video %s: %s", sid, exc)
            continue

    logger.info("Hoàn tất phiên chạy: thành công %d/%d video.", success_count, target_count)
    return success_count


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Agent Douyin -> TikTok & Facebook (Cloud Auto)")
    parser.add_argument(
        "--count",
        type=int,
        default=int(os.getenv("VIDEOS_PER_RUN", "1")),
        help="Số video xử lý trong mỗi lần chạy (mặc định 1; 3 lần/ngày = 3 video/ngày)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ tạo video thành phẩm, không đăng lên mạng xã hội",
    )
    args = parser.parse_args()
    run_once(max_videos_this_run=args.count, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
