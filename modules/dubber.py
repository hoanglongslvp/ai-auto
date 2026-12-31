import asyncio
import subprocess
from pathlib import Path
from typing import Any
import edge_tts
from config import OUTPUT_DIR, WORK_DIR, get_ffmpeg_exe, reload_settings


def _get_media_duration(media_path: Path) -> float:
    """Lấy thời lượng (giây) của file audio/video bằng ffmpeg."""
    ffmpeg = get_ffmpeg_exe()
    res = subprocess.run(
        [ffmpeg, "-i", str(media_path)],
        capture_output=True,
        text=True,
    )
    # Parse "Duration: HH:MM:SS.xx" từ stderr
    for line in res.stderr.splitlines():
        if "Duration:" in line:
            part = line.split("Duration:")[1].split(",")[0].strip()
            h, m, s = part.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return 0.0


def _format_srt_time(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    h = ms // 3_600_000
    ms %= 3_600_000
    m = ms // 60_000
    ms %= 60_000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _write_srt(segments: list[dict[str, Any]], srt_path: Path) -> None:
    lines: list[str] = []
    idx = 1
    for seg in segments:
        text = str(seg.get("vi", "")).strip()
        if not text:
            continue
        start = float(seg["start"])
        end = max(start + 0.5, float(seg["end"]))
        lines.append(f"{idx}\n{_format_srt_time(start)} --> {_format_srt_time(end)}\n{text}\n")
        idx += 1
    srt_path.write_text("\n".join(lines), encoding="utf-8")


async def _synthesize_segment(
    text: str, out_mp3: Path, voice: str, rate: str, allow_edge: bool = True
) -> bool:
    """Trả về True nếu Edge TTS hoạt động, False nếu đã fallback sang gTTS."""
    last_err: Exception | None = None
    if allow_edge:
        try:
            communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
            await asyncio.wait_for(communicate.save(str(out_mp3)), timeout=12)
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                return True
        except Exception as exc:
            last_err = exc

    # Fallback sang Google TTS (miễn phí, ổn định, chỉ 0.5 giây/câu)
    try:
        from gtts import gTTS

        tts = gTTS(text=text, lang="vi", slow=False)
        tts.save(str(out_mp3))
        if out_mp3.exists() and out_mp3.stat().st_size > 500:
            return False
        raise RuntimeError("gTTS tạo file rỗng")
    except Exception as gtts_err:
        raise RuntimeError(f"Cả Edge TTS ({last_err}) và gTTS ({gtts_err}) đều lỗi.") from gtts_err


async def _generate_all_tts(
    segments: list[dict[str, Any]], tts_dir: Path, voice: str, rate: str
) -> list[tuple[dict[str, Any], Path]]:
    items: list[tuple[dict[str, Any], Path]] = []
    allow_edge = True
    for i, seg in enumerate(segments):
        text = str(seg.get("vi", "")).strip()
        if not text:
            continue
        out_mp3 = tts_dir / f"seg_{i:03d}.mp3"
        allow_edge = await _synthesize_segment(text, out_mp3, voice, rate, allow_edge=allow_edge)
        items.append((seg, out_mp3))
    return items


def _has_audio_stream(video_path: Path) -> bool:
    ffmpeg = get_ffmpeg_exe()
    res = subprocess.run([ffmpeg, "-i", str(video_path)], capture_output=True, text=True)
    return "Audio:" in res.stderr


def dub_and_mix_video(
    raw_video_path: Path,
    vi_segments: list[dict[str, Any]],
    job_id: str,
) -> Path:
    """
    Tạo giọng đọc tiếng Việt theo từng đoạn timestamp, tự căn chỉnh tốc độ nếu câu dài hơn khung hình,
    sau đó trộn lên video gốc NHƯNG VẪN GIỮ NGUYÊN TIẾNG GỐC (giảm âm lượng nền gốc để nghe rõ giọng Việt).
    """
    settings = reload_settings()
    ffmpeg = get_ffmpeg_exe()
    work_subdir = WORK_DIR / job_id
    tts_dir = work_subdir / "tts"
    tts_dir.mkdir(parents=True, exist_ok=True)

    voice = settings["tts_voice"]
    rate = settings["tts_rate"]
    orig_vol = settings["original_audio_volume"]
    dub_vol = settings["dub_audio_volume"]
    burn_subs = settings["burn_subtitles"]

    # 1. Sinh file TTS cho từng đoạn
    tts_items = asyncio.run(_generate_all_tts(vi_segments, tts_dir, voice, rate))
    if not tts_items:
        raise ValueError("Không có đoạn lời tiếng Việt nào để lồng tiếng.")

    # 2. Ghép các đoạn TTS vào đúng mốc thời gian (tránh chồng lấn, tự tăng tốc nhẹ nếu quá dài)
    video_duration = _get_media_duration(raw_video_path)
    cmd_inputs: list[str] = [ffmpeg, "-y"]
    filter_parts: list[str] = []
    mix_labels: list[str] = []

    current_cursor = 0.0
    for idx, (seg, mp3_path) in enumerate(tts_items):
        seg_start = max(float(seg["start"]), current_cursor)
        next_start = (
            float(tts_items[idx + 1][0]["start"])
            if idx + 1 < len(tts_items)
            else max(float(seg["end"]), video_duration)
        )
        slot_duration = max(0.8, next_start - seg_start)
        tts_dur = _get_media_duration(mp3_path)

        # Nếu giọng Việt đọc dài hơn khoảng trống, tăng tốc nhẹ (tối đa 1.35x) cho khớp hình
        speed = 1.0
        if tts_dur > slot_duration and slot_duration > 0:
            speed = min(1.35, tts_dur / slot_duration)

        delay_ms = int(round(seg_start * 1000))
        cmd_inputs.extend(["-i", str(mp3_path)])

        chain = f"[{idx}:a]"
        if speed > 1.02:
            chain += f"atempo={speed:.3f},"
        chain += f"adelay={delay_ms}|{delay_ms},volume={dub_vol:.2f}[s{idx}]"
        filter_parts.append(chain)
        mix_labels.append(f"[s{idx}]")

        effective_dur = tts_dur / speed if speed > 0 else tts_dur
        current_cursor = seg_start + effective_dur + 0.05

    dub_track_path = work_subdir / "vi_dub_track.wav"
    if len(mix_labels) == 1:
        filter_complex = f"{filter_parts[0]};[s0]anull[dubout]"
    else:
        filter_complex = (
            ";".join(filter_parts)
            + f";{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=longest:normalize=0[dubout]"
        )

    cmd_dub = cmd_inputs + [
        "-filter_complex",
        filter_complex,
        "-map",
        "[dubout]",
        "-ar",
        "44100",
        "-ac",
        "2",
        str(dub_track_path),
    ]
    res = subprocess.run(cmd_dub, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg ghép track giọng Việt lỗi: {res.stderr}")

    # 3. Trộn giọng tiếng Việt vào video gốc (giữ nguyên âm thanh gốc ở mức orig_vol)
    output_path = OUTPUT_DIR / f"{job_id}_vi.mp4"
    has_orig_audio = _has_audio_stream(raw_video_path)

    srt_path = work_subdir / "subtitles_vi.srt"
    _write_srt(vi_segments, srt_path)

    cmd_merge = [
        ffmpeg,
        "-y",
        "-i",
        str(raw_video_path),
        "-i",
        str(dub_track_path),
    ]

    # Audio mixing filter: giữ nguyên tiếng gốc (hạ xuống orig_vol) + giọng Việt rõ nét
    if has_orig_audio:
        audio_filter = (
            f"[0:a]volume={orig_vol:.2f}[orig];"
            f"[1:a]volume=1.0[dub];"
            f"[orig][dub]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]"
        )
    else:
        audio_filter = "[1:a]anull[aout]"

    if burn_subs and srt_path.exists():
        # Escape path cho ffmpeg subtitles filter trên Windows
        escaped_srt = (
            str(srt_path)
            .replace("\\", "/")
            .replace(":", "\\:")
            .replace("'", "\\'")
        )
        sub_style = (
            "FontName=Arial,FontSize=18,PrimaryColour=&H00FFFFFF,"
            "OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=1,MarginV=45"
        )
        video_filter = f"[0:v]subtitles='{escaped_srt}':force_style='{sub_style}'[vout]"
        cmd_merge.extend(
            [
                "-filter_complex",
                f"{video_filter};{audio_filter}",
                "-map",
                "[vout]",
                "-map",
                "[aout]",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "22",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-shortest",
                str(output_path),
            ]
        )
    else:
        cmd_merge.extend(
            [
                "-filter_complex",
                audio_filter,
                "-map",
                "0:v:0",
                "-map",
                "[aout]",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-shortest",
                str(output_path),
            ]
        )

    res2 = subprocess.run(cmd_merge, capture_output=True, text=True)
    if res2.returncode != 0:
        raise RuntimeError(f"FFmpeg xuất video thành phẩm lỗi: {res2.stderr}")

    return output_path
