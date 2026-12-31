import hashlib
import shutil
import subprocess
from pathlib import Path
import httpx
from config import RAW_DIR, get_ffmpeg_exe


def _safe_id(source_url: str, source_id: str = "") -> str:
    if source_id:
        clean = "".join(c for c in source_id if c.isalnum() or c in "-_")
        if clean:
            return clean[:64]
    return hashlib.md5(source_url.encode("utf-8")).hexdigest()[:16]


def download_video(source_url: str, source_id: str = "", direct_video_url: str = "") -> Path:
    """
    Tải video về thư mục data/raw/.
    Hỗ trợ:
    - Đường dẫn file local (để test hoặc tải thủ công)
    - Direct MP4 URL không watermark (từ TikHub / Apify)
    - Link trang Douyin/TikTok/YouTube qua yt-dlp
    """
    vid_key = _safe_id(source_url, source_id)
    out_path = RAW_DIR / f"{vid_key}.mp4"
    if out_path.exists() and out_path.stat().st_size > 10_000:
        return out_path

    # 1. File local
    local_candidate = Path(source_url)
    if local_candidate.exists() and local_candidate.is_file():
        shutil.copy2(local_candidate, out_path)
        return out_path

    # 2. Direct MP4 URL (không watermark)
    url_to_fetch = direct_video_url or source_url
    if direct_video_url or url_to_fetch.lower().split("?")[0].endswith(".mp4"):
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Referer": "https://www.douyin.com/",
        }
        with httpx.Client(follow_redirects=True, timeout=120) as client:
            with client.stream("GET", url_to_fetch, headers=headers) as resp:
                resp.raise_for_status()
                with open(out_path, "wb") as f:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 64):
                        f.write(chunk)
        if out_path.exists() and out_path.stat().st_size > 10_000:
            return out_path

    # 3. Fallback qua yt-dlp
    ffmpeg_dir = str(Path(get_ffmpeg_exe()).parent)
    out_template = str(RAW_DIR / f"{vid_key}.%(ext)s")
    cmd = [
        "yt-dlp",
        "--no-playlist",
        "--ffmpeg-location",
        ffmpeg_dir,
        "-f",
        "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "--merge-output-format",
        "mp4",
        "-o",
        out_template,
        source_url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"yt-dlp tải thất bại: {res.stderr.strip() or res.stdout.strip()}")

    if not out_path.exists():
        matches = list(RAW_DIR.glob(f"{vid_key}.*"))
        if not matches:
            raise FileNotFoundError(f"Không tìm thấy file video sau khi tải: {source_url}")
        return matches[0]
    return out_path
