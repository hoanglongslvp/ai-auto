import json
import subprocess
from pathlib import Path
from typing import Any
from config import WORK_DIR, get_ffmpeg_exe, reload_settings


def extract_audio(video_path: Path, work_subdir: Path) -> Path:
    """Tách audio chuẩn 16kHz mono WAV từ video gốc bằng ffmpeg."""
    audio_path = work_subdir / "original_audio.wav"
    ffmpeg = get_ffmpeg_exe()
    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(audio_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg tách audio lỗi: {res.stderr}")
    return audio_path


def transcribe_with_whisper(audio_path: Path, model_size: str = "small") -> list[dict[str, Any]]:
    """Tách lời tiếng Trung có timestamp bằng faster-whisper (chạy local miễn phí)."""
    from faster_whisper import WhisperModel

    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments_iter, _info = model.transcribe(
        str(audio_path),
        language="zh",
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400},
    )
    results: list[dict[str, Any]] = []
    for seg in segments_iter:
        text = seg.text.strip()
        if not text:
            continue
        results.append(
            {
                "start": round(float(seg.start), 2),
                "end": round(float(seg.end), 2),
                "text": text,
            }
        )
    return results


def transcribe_with_gemini(audio_path: Path, api_key: str, model_name: str) -> list[dict[str, Any]]:
    """Tách lời tiếng Trung có timestamp bằng Gemini API (nhanh, nhẹ máy)."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    audio_bytes = audio_path.read_bytes()
    prompt = (
        "Hãy nghe file âm thanh tiếng Trung này và tách toàn bộ lời nói thành các đoạn ngắn có mốc thời gian chính xác.\n"
        "Trả về DUY NHẤT một mảng JSON hợp lệ theo định dạng:\n"
        '[{"start": 0.0, "end": 3.2, "text": "lời tiếng Trung"}]\n'
        "Không thêm giải thích hay markdown."
    )
    resp = client.models.generate_content(
        model=model_name,
        contents=[
            types.Part.from_bytes(data=audio_bytes, mime_type="audio/wav"),
            prompt,
        ],
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    data = json.loads(resp.text)
    if not isinstance(data, list):
        raise ValueError("Gemini không trả về danh sách segments hợp lệ.")
    return [
        {
            "start": round(float(item["start"]), 2),
            "end": round(float(item["end"]), 2),
            "text": str(item["text"]).strip(),
        }
        for item in data
        if str(item.get("text", "")).strip()
    ]


def transcribe_video(video_path: Path, job_id: str) -> list[dict[str, Any]]:
    """Tách audio và chuyển giọng nói tiếng Trung thành các đoạn text + timestamp."""
    settings = reload_settings()
    work_subdir = WORK_DIR / job_id
    work_subdir.mkdir(parents=True, exist_ok=True)
    audio_path = extract_audio(video_path, work_subdir)

    engine = settings["transcribe_engine"]
    if engine == "gemini" and settings["gemini_api_key"]:
        segments = transcribe_with_gemini(
            audio_path, settings["gemini_api_key"], settings["gemini_model"]
        )
    else:
        segments = transcribe_with_whisper(audio_path, settings["whisper_model_size"])

    (work_subdir / "zh_segments.json").write_text(
        json.dumps(segments, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return segments
