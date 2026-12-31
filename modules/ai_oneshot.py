import json
from pathlib import Path
from typing import Any
from config import WORK_DIR, reload_settings
from modules.transcriber import extract_audio


def transcribe_and_translate_oneshot(
    video_path: Path,
    job_id: str,
    original_title: str = "",
    topic: str = "",
) -> dict[str, Any]:
    """
    Gọi 1 lần duy nhất Gemini API (gói miễn phí) để:
    1. Nghe trực tiếp audio tiếng Trung của video -> tách lời có mốc thời gian chính xác
    2. Dịch sang tiếng Việt tự nhiên theo văn phong TikTok/Reels
    3. Sinh tiêu đề, caption và hashtag tiếng Việt

    Ưu điểm: Không cần tải model Whisper nặng, chạy siêu nhanh trên GitHub Actions miễn phí.
    """
    settings = reload_settings()
    api_key = settings["gemini_api_key"]
    if not api_key:
        raise RuntimeError("Thiếu GEMINI_API_KEY.")

    work_subdir = WORK_DIR / job_id
    work_subdir.mkdir(parents=True, exist_ok=True)
    audio_path = extract_audio(video_path, work_subdir)

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    audio_bytes = audio_path.read_bytes()

    prompt = f"""Bạn là biên tập viên TikTok/Facebook Reels chuyên nghiệp tại Việt Nam.
Hãy nghe file âm thanh tiếng Trung của video này (chủ đề: "{topic}", tiêu đề gốc: "{original_title}") và thực hiện đồng thời:
1. Tách toàn bộ lời nói tiếng Trung thành các đoạn ngắn có mốc thời gian `start`, `end` (tính bằng giây, chính xác theo audio).
2. Dịch từng đoạn sang tiếng Việt tự nhiên, cuốn hút theo văn nói video ngắn, độ dài khớp với thời lượng (end - start) để đọc lồng tiếng không bị quá nhanh.
3. Tạo:
   - `vi_title`: Tiêu đề tiếng Việt ngắn gọn, hấp dẫn (< 80 ký tự).
   - `vi_caption`: Mô tả ngắn 2-3 dòng kích thích tương tác.
   - `vi_hashtags`: 5-7 hashtag tiếng Việt liên quan (ví dụ: #xuhuong #meovat #review).

Nếu video chỉ có nhạc nền mà không có lời nói, vẫn trả về 1-2 đoạn lời bình tiếng Việt ngắn giới thiệu nội dung video dựa trên tiêu đề gốc.

Trả về DUY NHẤT JSON hợp lệ theo đúng cấu trúc sau:
{{
  "segments": [
    {{"start": 0.0, "end": 2.8, "zh": "lời gốc", "vi": "lời tiếng Việt"}}
  ],
  "vi_title": "...",
  "vi_caption": "...",
  "vi_hashtags": "..."
}}"""

    resp = client.models.generate_content(
        model=settings["gemini_model"],
        contents=[
            types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav"),
            prompt,
        ],
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    result = json.loads(resp.text)
    if "segments" not in result or not isinstance(result["segments"], list):
        raise ValueError("Gemini không trả về danh sách segments hợp lệ.")

    (work_subdir / "oneshot_result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result
