import json
from typing import Any
from config import reload_settings


def translate_segments(
    zh_segments: list[dict[str, Any]],
    original_title: str = "",
    topic: str = "",
) -> dict[str, Any]:
    """
    Dịch lời tiếng Trung sang tiếng Việt tự nhiên theo phong cách video ngắn TikTok/Reels,
    đồng thời tạo tiêu đề, caption và hashtag tiếng Việt.
    Trả về:
    {
        "segments": [{"start": float, "end": float, "zh": str, "vi": str}, ...],
        "vi_title": str,
        "vi_caption": str,
        "vi_hashtags": str
    }
    """
    settings = reload_settings()
    api_key = settings["gemini_api_key"]
    if not api_key:
        raise RuntimeError(
            "Chưa cấu hình GEMINI_API_KEY trong file .env để dịch tiếng Trung sang tiếng Việt."
        )

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    payload = {
        "topic": topic,
        "original_title": original_title,
        "segments": zh_segments,
    }
    prompt = f"""Bạn là biên tập viên nội dung TikTok/Facebook Reels chuyên nghiệp tại Việt Nam.
Nhiệm vụ: Dịch các đoạn lời thoại tiếng Trung sang tiếng Việt để lồng tiếng (voiceover) cho video ngắn.

Yêu cầu QUAN TRỌNG:
1. Giữ nguyên số lượng đoạn và chính xác mốc thời gian `start`, `end` của từng đoạn.
2. Dịch tự nhiên, cuốn hút, ngắn gọn theo văn nói tiếng Việt (không dịch word-by-word khô cứng).
3. Độ dài câu tiếng Việt phải tương đương thời lượng (end - start) để khi đọc voiceover không bị quá nhanh hay bị chồng lấn.
4. Viết thêm:
   - `vi_title`: Tiêu đề tiếng Việt ngắn gọn, hấp dẫn (< 80 ký tự).
   - `vi_caption`: Mô tả ngắn thu hút tương tác khi đăng TikTok/Facebook Reels (2-3 dòng).
   - `vi_hashtags`: 5-7 hashtag tiếng Việt liên quan (ví dụ: #meovat #xuhuong #review).

Dữ liệu đầu vào:
{json.dumps(payload, ensure_ascii=False)}

Trả về DUY NHẤT JSON hợp lệ theo cấu trúc:
{{
  "segments": [
    {{"start": 0.0, "end": 2.5, "zh": "...", "vi": "..."}}
  ],
  "vi_title": "...",
  "vi_caption": "...",
  "vi_hashtags": "..."
}}"""

    resp = client.models.generate_content(
        model=settings["gemini_model"],
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    result = json.loads(resp.text)
    if "segments" not in result or not isinstance(result["segments"], list):
        raise ValueError("Gemini trả về định dạng dịch không hợp lệ.")
    return result
