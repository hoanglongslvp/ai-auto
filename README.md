# AI Agent: Douyin → Lồng tiếng Việt → TikTok & Facebook

Hệ thống tự động hàng ngày tìm video Douyin hot mới nhất theo chủ đề, tải về, tách lời tiếng Trung, dịch sang tiếng Việt tự nhiên, lồng tiếng Việt (giữ nguyên âm thanh gốc ở mức nền 25%) + gắn phụ đề tiếng Việt, và đăng lên Facebook Reels & TikTok.

## Cấu trúc thư mục
- `.env` — File cấu hình (điền API key & chủ đề tại đây)
- `config.py` — Đọc cấu hình & tự động tìm `ffmpeg`
- `database.py` — SQLite lưu lịch sử video (tránh đăng trùng)
- `modules/douyin_finder.py` — Tìm video Douyin hot mới nhất theo chủ đề (TikHub / Apify)
- `modules/downloader.py` — Tải video không logo (direct URL hoặc `yt-dlp`)
- `modules/transcriber.py` — Tách audio & nhận diện lời tiếng Trung có timestamp (`faster-whisper` local hoặc Gemini)
- `modules/translator.py` — Dịch sang tiếng Việt tự nhiên + viết tiêu đề/caption/hashtag (`Gemini API`)
- `modules/dubber.py` — Tạo giọng đọc tiếng Việt (`edge-tts` miễn phí) + trộn âm thanh giữ tiếng gốc + gắn phụ đề (`ffmpeg`)
- `modules/publisher.py` — Đăng Facebook Reels (Graph API) & TikTok (Content Posting API / Webhook)
- `pipeline.py` — Điều phối toàn bộ 5 bước
- `web_app.py` & `templates/index.html` — Giao diện Web Dashboard + lịch chạy tự động hàng ngày (`APScheduler`)
- `start.bat` — Click đúp để mở Dashboard tại `http://127.0.0.1:8000`

## Khởi chạy nhanh
1. Điền các key cần thiết vào file `.env`.
2. Click đúp `start.bat` (hoặc chạy `.venv\Scripts\python.exe run.py`).
3. Mở trình duyệt tại `http://127.0.0.1:8000`.
