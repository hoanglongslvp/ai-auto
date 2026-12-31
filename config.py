from pathlib import Path
import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)

DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
WORK_DIR = DATA_DIR / "work"
OUTPUT_DIR = DATA_DIR / "output"
DB_PATH = DATA_DIR / "agent.db"

for _d in (DATA_DIR, RAW_DIR, WORK_DIR, OUTPUT_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def get_ffmpeg_exe() -> str:
    """Trả về đường dẫn ffmpeg (ưu tiên hệ thống, fallback sang imageio-ffmpeg)."""
    import shutil

    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def reload_settings() -> dict:
    load_dotenv(BASE_DIR / ".env", override=True)
    topics_raw = os.getenv("DOUYIN_TOPICS", "生活小技巧,美食教程,科技数码")
    topics = [t.strip() for t in topics_raw.split(",") if t.strip()]
    times_raw = os.getenv("SCHEDULE_TIMES", "08:30,13:30,19:30")
    schedule_times = [t.strip() for t in times_raw.split(",") if t.strip()]

    return {
        "douyin_topics": topics,
        "daily_video_limit": int(os.getenv("DAILY_VIDEO_LIMIT", "3")),
        "schedule_times": schedule_times,
        "publish_mode": os.getenv("PUBLISH_MODE", "review").strip().lower(),
        "tikhub_api_key": os.getenv("TIKHUB_API_KEY", "").strip(),
        "apify_api_token": os.getenv("APIFY_API_TOKEN", "").strip(),
        "gemini_api_key": os.getenv("GEMINI_API_KEY", "").strip(),
        "gemini_model": os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip(),
        "transcribe_engine": os.getenv("TRANSCRIBE_ENGINE", "whisper").strip().lower(),
        "whisper_model_size": os.getenv("WHISPER_MODEL_SIZE", "small").strip(),
        "tts_voice": os.getenv("TTS_VOICE", "vi-VN-HoaiMyNeural").strip(),
        "tts_rate": os.getenv("TTS_RATE", "+5%").strip(),
        "original_audio_volume": float(os.getenv("ORIGINAL_AUDIO_VOLUME", "0.25")),
        "dub_audio_volume": float(os.getenv("DUB_AUDIO_VOLUME", "1.25")),
        "burn_subtitles": os.getenv("BURN_SUBTITLES", "false").strip().lower() == "true",
        "fb_page_id": os.getenv("FB_PAGE_ID", "").strip(),
        "fb_page_access_token": os.getenv("FB_PAGE_ACCESS_TOKEN", "").strip(),
        "tiktok_access_token": os.getenv("TIKTOK_ACCESS_TOKEN", "").strip(),
        "tiktok_webhook_url": os.getenv("TIKTOK_WEBHOOK_URL", "").strip(),
    }
