# 🎬 Project 3 — Xây dựng Hệ thống Streaming

> **Môn học:** Công nghệ Truyền thông Đa phương tiện
> **Khoa:** Mạng máy tính & Truyền thông — UIT
> **Giảng viên:** ThS. Đỗ Thị Hương Lan

Hệ thống streaming hoàn chỉnh dựa trên **nginx + nginx-rtmp-module**, hỗ trợ
**VOD (RTMP + HLS)**, **Livestream (Camera / OBS / ffmpeg)**, **Restreaming**
(YouTube/Facebook), **Adaptive Bitrate Streaming (ABR 360p/720p/1080p)**,
**Record**, **Thống kê** và **Web player** hiện đại.

---

## 📋 Mục lục

1. [Tính năng](#-tính-năng)
2. [Kiến trúc](#-kiến-trúc)
3. [Yêu cầu hệ thống](#-yêu-cầu-hệ-thống)
4. [Chạy nhanh (3 lệnh)](#-chạy-nhanh-3-lệnh)
5. [Các URL quan trọng](#-các-url-quan-trọng)
6. [Hướng dẫn từng chức năng](#-hướng-dẫn-từng-chức-năng)
7. [Cấu trúc thư mục](#-cấu-trúc-thư-mục)
8. [Kiểm thử tự động](#-kiểm-thử-tự-động)
9. [Triển khai thủ công trên Linux (theo tài liệu lab)](#-triển-khai-thủ-công-trên-linux-theo-tài-liệu-lab)
10. [Xử lý sự cố](#-xử-lý-sự-cố)

---

## ✅ Tính năng

Bảng đối chiếu với yêu cầu của đề bài:

| STT | Chức năng | Trạng thái | Nơi thực hiện |
|----:|-----------|:----------:|---------------|
| 1 | Xem VOD qua RTMP | ✅ | app `vod` (nginx-rtmp) |
| 2 | Xem VOD qua HLS | ✅ | `location /vod/` + ffmpeg |
| 3 | Xem Livestream qua HLS | ✅ | app `live` → push `hls` |
| 4 | Phát Livestream từ Camera | ✅ | `scripts/demo_source.py camera` |
| 5 | Phát Livestream từ Software Encoder (OBS) | ✅ | OBS → `rtmp://…/live/stream` |
| 6 | Phát lại lên YouTube Live | ✅ | `restream_push.conf` (động) |
| 7 | Phát lại lên Facebook Live | ✅ | `restream_push.conf` (động) |
| 8 | Adaptive streaming (tuỳ chọn độ phân giải) | ✅ | 1–4 rendition, cấu hình được lúc chạy |
| 9 | Adaptive streaming (theo trạng thái mạng) | ✅ | HLS master playlist + hls.js |
| 10 | Thu (ghi lại) livestream | ✅ | `record all` + `/control` |
| 11 | Xem thông số, số liệu thống kê | ✅ | `/stat`, `/api/status` |
| 12 | Chức năng khác | ✅ | Cấu hình **chuẩn nén** (H.264/H.265/VP9/AV1), audio (AAC/MP3/Opus), fMP4, snapshot, clip, CORS, stub_status |

**Tính năng cộng thêm:** Web player (hls.js, chọn chất lượng, thống kê realtime
có đồ thị), REST API có Swagger docs, mock ingest để demo restream không cần
stream key thật, script kiểm thử tự động 12/12 chức năng.

---

## 🏗️ Kiến trúc

```
                    ┌──────────────────────────────────────────────┐
  OBS / Larix       │            nginx + nginx-rtmp                │
  Camera / ffmpeg   │                                              │
        │           │  app live  (RTMP ingest :1935)               │
        └── RTMP ──►│     ├── push → app hls   → /var/hls/live     │
     rtmp://:1935/  │     ├── abr.sh ×3 (đọc live/$name)           │
     live/<key>     │     │        ├── 1080p → /var/hls/abr/1080   │
                    │     │        ├──  720p → /var/hls/abr/720    │
                    │     │        └──  360p → /var/hls/abr/360    │
                    │     ├── record all → /var/media/records      │
                    │     └── push → YouTube / Facebook (restream) │
                    │                                              │
                    │  app vod  → /var/media/vod  (RTMP VOD)       │
                    │                                              │
                    │  HTTP :80                                    │
                    │    /            → web player (hls.js)        │
                    │    /live/…      → HLS gốc                    │
                    │    /abr/…       → HLS ABR 3 chất lượng       │
                    │    /vod/…       → HLS VOD                    │
                    │    /stat        → XML + XSL thống kê         │
                    │    /control/…   → record / drop / redirect   │
                    │    /api/…       → Control API (FastAPI)      │
                    └──────────────────────────────────────────────┘
                                    ▲
                    ┌───────────────┴──────────────┐
                    │  control-api (FastAPI :8090) │
                    │  đọc /stat.xml → JSON        │
                    │  record, restream, snapshot  │
                    └──────────────────────────────┘
```

**Luồng dữ liệu khi livestream:**

1. Encoder đẩy RTMP vào `app live`.
2. `live` **fan-out song song**:
   - `push` → `app hls` → ghi HLS gốc (`hls_fragment 2s`, `hls_nested on`).
   - `exec_push abr.sh` × 3 → đọc chính `live/$name`, transcode và ghi thẳng
     3 rendition HLS với GOP cố định 2s để các rendition **căn mốc keyframe**.
   - `record all` → ghi `.flv` vào `/var/media/records`.
   - `push` → YouTube/Facebook nếu cấu hình trong `restream_push.conf`.
3. Trình duyệt tải `/api/abr/master.m3u8`, hls.js tự đo băng thông và chuyển
   rendition (ABR). Người dùng có thể ép chất lượng thủ công.

> 💡 **Hai điểm kỹ thuật quan trọng** (đã gặp lỗi thật và đã sửa):
> - `worker_processes 1` — bộ ghi HLS của nginx-rtmp không an toàn đa tiến
>   trình (tranh file `index.m3u8.bak`), gây `hls: rename failed`.
> - `exec_push` **không hiểu dấu nháy** ⇒ mọi lệnh ffmpeg phức tạp phải gói
>   trong `abr.sh`, nếu không rendition không bao giờ được sinh.

---

## 💻 Yêu cầu hệ thống

| Thành phần | Phiên bản | Ghi chú |
|---|---|---|
| Docker Desktop | ≥ 4.x | Windows/macOS/Linux |
| Docker Compose | v2 | đi kèm Docker Desktop |
| FFmpeg (máy host) | ≥ 5.x | để chạy `demo_source.py` / `verify.py` |
| Python | ≥ 3.9 | cho script quản lý (tuỳ chọn) |

> Trong container đã có sẵn `ffmpeg`, `nginx 1.18.0`, `nginx-rtmp-module`.
> Máy host chỉ cần Docker + ffmpeg nếu muốn phát từ webcam.

---

## 🚀 Chạy nhanh (3 lệnh)

```bash
# 1) Build + khởi động nginx-rtmp và control-api
py -3 scripts/manage.py up          # hoặc: docker compose up -d --build

# 2) Tạo video VOD mẫu và convert sang HLS
py -3 scripts/manage.py sample

# 3) Mở trình duyệt
#    http://localhost/
```

Để có luồng live demo ngay (không cần OBS):

```bash
# Cách A — dùng profile demo (nguồn giả lập chạy trong Docker)
py -3 scripts/manage.py demo

# Cách B — phát từ máy host bằng ffmpeg
py -3 scripts/demo_source.py testsrc --seconds 300

# Cách C — phát từ webcam thật
py -3 scripts/demo_source.py camera
```

---

## 🔗 Các URL quan trọng

| Mục đích | URL |
|---|---|
| 🎬 Web player | <http://localhost/> |
| 📊 Thống kê XML | <http://localhost/stat> |
| 📊 Thống kê JSON | <http://localhost/api/status> |
| 🔌 API Swagger | <http://localhost/api/docs> |
| ❤️ Health check | <http://localhost/healthz> |
| 📈 nginx stub_status | <http://localhost/nginx_status> |
| 📡 RTMP ingest (live) | `rtmp://localhost:1935/live/stream` |
| 🎞️ RTMP VOD | `rtmp://localhost:1935/vod/sample.mp4` |
| 📺 HLS live | <http://localhost/live/stream/index.m3u8> |
| 📶 HLS ABR | <http://localhost/api/abr/master.m3u8> |
| 📼 HLS VOD | <http://localhost/vod/sample/index.m3u8> |
| 🎬 **Video.js player** | <http://localhost/vod-videojs.html> |
| 📱 **QR mở trên điện thoại** | <http://localhost/qr.html> |
| 📲 **Cài thành app (PWA)** | mở trang chủ → nút **📲 Cài app** |

---

## 📖 Hướng dẫn từng chức năng

### 1️⃣ VOD qua RTMP (VLC)

```bash
# Copy video vào thư mục VOD của container
docker compose cp video.mp4 streaming:/var/media/vod/
```

Mở **VLC → Media → Open Network Stream**:

```
rtmp://localhost:1935/vod/video.mp4
```

Kiểm tra bằng CLI:

```bash
ffprobe -v error -show_streams rtmp://localhost:1935/vod/sample.mp4
```

### 2️⃣ VOD qua HLS (video.js / hls.js)

Convert bằng lệnh đúng như tài liệu lab:

```bash
docker compose exec streaming ffmpeg -i /var/media/vod/sample.mp4 \
  -profile:v baseline -level 3.0 -s 720x400 \
  -start_number 0 -hls_time 10 -hls_list_size 0 -strict -2 \
  -f hls /var/hls/vod/sample/index.m3u8
```

Hoặc bấm nút **▶️ Convert** trong tab **VOD** của web player.

Xem tại: <http://localhost/vod/sample/index.m3u8>

**Phát bằng Video.js (đúng mục 4.2 Bước 4 của đề):**

👉 <http://localhost/vod-videojs.html>

Trang này dùng **Video.js 8 + videojs-http-streaming (VHS)**, đã vendor sẵn
trong `/vendor/` nên chạy được cả khi không có Internet. Mẫu HTML đúng như
tài liệu:

```html
<link href="/vendor/video-js.min.css" rel="stylesheet">
<video id="my-video" class="video-js vjs-default-skin" controls
       preload="auto" data-setup='{}'>
  <source src="/vod/sample/index.m3u8" type="application/x-mpegURL">
</video>
<script src="/vendor/video.min.js"></script>
```

**Phát bằng VLC (RTMP):**

```bash
"C:\Program Files\VideoLAN\VLC\vlc.exe" rtmp://localhost:1935/vod/sample.mp4
```

Đã kiểm chứng bằng VLC thật — log cho thấy:
`access module matching "rtmp"` → `Successfully connected to port 1935` →
`Reinit context to 1280x720` → `codec (h264) started`.


### 3️⃣ Livestream qua HLS

```bash
py -3 scripts/demo_source.py testsrc
```

→ <http://localhost/live/stream/index.m3u8>

### 4️⃣ Livestream từ Camera

```bash
# Liệt kê camera
py -3 scripts/demo_source.py --list-cameras

# Phát từ camera đầu tiên → /live/cam1
py -3 scripts/demo_source.py camera
```

Trên điện thoại: dùng **Larix Broadcaster**
`rtmp://<ip-máy-tính>:1935/live/cam1`

### 5️⃣ Livestream từ OBS

**Settings → Stream → Service: Custom**

| Trường | Giá trị |
|---|---|
| Server | `rtmp://localhost:1935/live` |
| Stream Key | `stream` |

**Settings → Output**: Encoder `x264`, Rate Control `CBR`, Bitrate `2500–4000 Kbps`,
Keyframe Interval `2`, Profile `main`, **tick "zerolatency"** nếu có.

> ⚠️ Keyframe interval = 2s là điều kiện để ABR chuyển mượt.

### 6️⃣ & 7️⃣ Restream lên YouTube / Facebook

**Cách 1 — qua web UI:** tab **⚙️ Điều khiển → 🌐 Restream**, dán URL đích.

**Cách 2 — qua API:**

```bash
curl -X POST http://localhost/api/restream \
  -H "Content-Type: application/json" \
  -d '{"platform":"youtube","url":"rtmp://a.rtmp.youtube.com/live2/xxxx-xxxx-xxxx"}'
```

URL đích:

| Nền tảng | RTMP URL |
|---|---|
| YouTube | `rtmp://a.rtmp.youtube.com/live2/<STREAM_KEY>` |
| Facebook | `rtmps://live-api-s.facebook.com:443/rtmp/<STREAM_KEY>` |
| Twitch | `rtmp://live.twitch.tv/app/<STREAM_KEY>` |

Sau khi thêm, API tự ghi `restream_push.conf` và **reload nginx** — không cần restart.

**Demo không cần stream key thật:**

```bash
py -3 scripts/manage.py demo
curl -X POST http://localhost/api/restream \
  -H "Content-Type: application/json" \
  -d '{"platform":"youtube","url":"rtmp://mock-ingest:1935/live/yt-demo"}'

# Kiểm tra mock ingest đã nhận luồng
curl -s http://localhost:8081/stat.xml | head -40
# hoặc từ máy host:
curl http://localhost:8081/stat.xml
```

> ⚠️ **Lưu ý về thời điểm áp dụng restream:** nginx-rtmp đọc danh sách `push`
> **lúc bắt đầu publish**. Vì vậy nếu đang có luồng chạy mà bạn thêm đích
> restream mới, hãy **dừng và publish lại** (Stop → Start trong OBS) để
> luồng mới nhận cấu hình. API đã tự ghi file + reload nginx, không cần
> restart container.

**Kiểm chứng bằng bằng chứng thật:** sau khi publish lại, `/stat.xml` trên
mock-ingest sẽ hiện `<name>yt-demo</name>` kèm `<publishing/>` và bitrate
`bw_video` > 0 — nghĩa là nginx đã thực sự đẩy luồng sang đích ngoài.

### 8️⃣ Adaptive streaming — tuỳ chọn độ phân giải

Tab **📶 Adaptive** → chọn chất lượng hoặc **Tự động**.
Danh sách chất lượng lấy trực tiếp từ master playlist và **thay đổi theo cấu hình**
của bạn (1–4 mức).

### 8️⃣b Cấu hình độ phân giải & chuẩn nén (theo yêu cầu đề)

Tab **📶 Adaptive → ⚙️ Cấu hình mã hoá & độ phân giải** cho phép chọn:

| Nhóm | Giá trị chọn được |
|---|---|
| Chuẩn nén video | **H.264 (AVC)**, **H.265 (HEVC)**, VP9, AV1 |
| Chuẩn nén audio | AAC, MP3, Opus, `copy` (giữ nguyên) |
| Preset | ultrafast → fast (tốc độ ↔ chất lượng) |
| Profile H.264 | baseline / main / high |
| Kiểu segment | **MPEG-TS** hoặc **fMP4** |
| GOP | 10–300 frame (60 ≈ 2 giây) |
| Thang chất lượng | **1–4 mức**, mỗi mức sửa được chiều cao, bitrate, maxrate, bufsize, audio bitrate |

Lưu là áp dụng ngay cho **lần publish kế tiếp** (Stop → Start trong OBS) —
không cần sửa file cấu hình, không restart container.

Cấu hình được lưu ở `/etc/nginx/streaming/encoder.conf` và `abr.sh` đọc lại
mỗi khi một rendition khởi động:

```bash
# Xem cấu hình hiện tại
curl -s http://localhost/api/encoder | python3 -m json.tool

# Đổi sang H.265, 2 mức 720p + 480p
curl -X PUT http://localhost/api/encoder -H "Content-Type: application/json" -d '{
  "vcodec":"libx265","acodec":"aac","preset":"ultrafast","profile":"main",
  "tune":"zerolatency","segment_type":"mpegts","gop":60,
  "ladder":[
    {"height":720,"bitrate":"1500k","maxrate":"1650k","bufsize":"3000k","audio_bitrate":"96k"},
    {"height":480,"bitrate":"800k","maxrate":"880k","bufsize":"1600k","audio_bitrate":"64k"}
  ]}'

# Khôi phục mặc định
curl -X POST http://localhost/api/encoder/reset
```

> ℹ️ Hệ thống **không upscale**: nếu nguồn 720p thì mức "1080p" vẫn ra 720p
> (`scale=-2:'min(H,ih)'`). Đây là hành vi đúng, tránh phóng to giả tạo.

### 9️⃣ Adaptive streaming — theo trạng thái mạng

Để **🔄 Tự động**, hls.js đo băng thông thực tế mỗi segment và chuyển rendition.
Mô phỏng mạng yếu: Chrome DevTools → **Network → throttle** (Slow 3G) →
player tự tụt xuống mức thấp nhất trong ladder.

Kiểm tra master playlist:

```bash
curl -s http://localhost/api/abr/master.m3u8
```

```m3u8
#EXTM3U
#EXT-X-VERSION:3
#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=1920x1080,CODECS="avc1.4d401f,mp4a.40.2"
/abr/1080/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1500000,RESOLUTION=1280x720,CODECS="avc1.4d401f,mp4a.40.2"
/abr/720/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=600000,RESOLUTION=640x360,CODECS="avc1.4d401f,mp4a.40.2"
/abr/360/index.m3u8
```

Kiểm thử tự động phần cấu hình mã hoá:

```bash
py -3 scripts/test_encoder.py        # 4 kịch bản: HEVC, MP3, fMP4, reset
```

### 🔟 Record (ghi lại livestream)

**Cách 1 — tự động (cấu hình sẵn):** `application live` đã có

```nginx
record all;
record_path /var/media/records;
record_unique on;
record_suffix -%d-%m-%Y-%H_%M_%S.flv;
```

⇒ mọi luồng live **tự động được ghi** ra `/var/media/records/`.

**Cách 2 — bật/tắt theo yêu cầu** qua module `rtmp_control`
(phù hợp khi muốn ghi có chọn lọc):

```bash
curl "http://localhost/control/record/start?app=live&name=stream"
curl "http://localhost/control/record/stop?app=live&name=stream"
```

> ⚠️ **Quan trọng:** `/control/record/start` chỉ hoạt động khi app đã có
> `record all;` (hoặc `record audio|video;`). Nếu để `record off;` thì
> nginx tạo file nhưng **ghi 0 byte**. Đây là hành vi của nginx-rtmp, không
> phải lỗi cấu hình.

**Qua web UI:** tab **⚙️ Điều khiển → ⏺️ Ghi hình** → *Bắt đầu* / *Dừng*.
File xem/tải tại `http://localhost/records/`.

**Tự động dọn bản ghi (quan trọng):** `record all` ghi **mọi** luồng nên file
sẽ tích tụ rất nhanh (mỗi luồng 720p ~30 MB/phút). Hệ thống tự dọn theo giới hạn:

| Biến môi trường | Mặc định | Ý nghĩa |
|---|---|---|
| `RECORD_KEEP_FILES` | `20` | giữ tối đa 20 file mới nhất |
| `RECORD_MAX_TOTAL_MB` | `2048` | tổng dung lượng tối đa 2 GB |

Dọn diễn ra **khi service khởi động** và **mỗi lần bắt đầu ghi**. Dọn tay:

```bash
curl -X POST "http://localhost/api/records/prune?keep=10&max_mb=1024"
```

> ⚠️ **Bài học thực tế:** trong lúc phát triển, 60 file record tích tụ **11 GB**
> làm ổ ảo Docker phình ra; host chỉ còn 10.7 GB trống và **containerd crash
> (SIGBUS)**. Sau khi bật cơ chế dọn tự động, dung lượng về 2 GB và host còn
> 26.7 GB. Nếu dùng `record all`, **nhất định** phải giữ giới hạn này.

Kiểm chứng:

```bash
docker compose exec streaming ls -lh /var/media/records/ | tail -3
docker compose exec streaming du -sh /var/media/records
```

### 1️⃣1️⃣ Thống kê

| Kênh | Dữ liệu |
|---|---|
| `http://localhost/stat` | XML + XSL (bảng đẹp) |
| `http://localhost/stat.xml` | XML thuần |
| `http://localhost/api/status` | JSON đã parse (bitrate, codec, resolution, client) |
| `http://localhost/api/streams` | JSON gọn |
| `http://localhost/nginx_status` | stub_status của nginx |

---

## 📁 Cấu trúc thư mục

```
project - xây dựng hệ thống streaming/
├── docker-compose.yml            # 4 service: streaming, control-api, mock-ingest, test-source
├── README.md                     # tài liệu này
├── Project3.pdf                  # đề bài
│
├── docker/
│   ├── nginx/
│   │   ├── Dockerfile            # build nginx 1.18.0 + OpenSSL 1.1.1s + rtmp-module
│   │   ├── nginx.conf            # toàn bộ cấu hình RTMP/HLS/ABR/record/stat
│   │   ├── encoder.conf          # cấu hình codec + ladder mặc định (runtime)
│   │   ├── abr.sh                # sinh rendition theo encoder.conf
│   │   ├── entrypoint.sh         # chuẩn bị thư mục + reload-watcher
│   │   └── html/                 # web player (được mount read-only)
│   │       ├── index.html
│   │       ├── app.js
│   │       ├── style.css
│   │       ├── vod-videojs.html  # player Video.js (mục 4.2 Bước 4)
│   │       ├── qr.html           # QR mở trên điện thoại
│   │       ├── manifest.webmanifest  # PWA manifest
│   │       ├── sw.js             # service worker (cache vỏ app)
│   │       ├── icons/            # icon PWA 192/512/maskable
│   │       ├── vendor/           # video.js + qrcode (vendored, offline)
│   │       └── poster-*.svg
│   │
│   ├── control-api/
│   │   ├── Dockerfile
│   │   ├── app.py                # FastAPI: status, record, restream, snapshot, clip
│   │   └── requirements.txt
│   │
│   ├── mock-ingest/              # "YouTube/Facebook" giả lập để test restream
│   │   ├── Dockerfile
│   │   ├── nginx.conf
│   │   └── entrypoint.sh
│   │
│   └── test-source/
│       ├── Dockerfile
│       └── loop.sh               # ffmpeg testsrc đẩy luồng liên tục
│
├── scripts/
│   ├── manage.py                 # CLI quản lý: up/demo/down/status/test/sample
│   ├── verify.py                 # kiểm thử tự động 12 chức năng
│   ├── test_encoder.py           # kiểm thử cấu hình codec/độ phân giải
│   ├── test_config.py            # kiểm tra tĩnh 177 điểm cấu hình
│   ├── check_endpoints.py        # kiểm tra endpoint của web player
│   ├── audit_remote.py           # audit một server bên ngoài
│   ├── demo_source.py            # giả lập nguồn: testsrc / camera / screen / file
│   ├── build_report.py           # sinh báo cáo HTML
│   ├── build_docx.py             # sinh báo cáo DOCX (nộp bài)
│   └── build_audit_pdf.py        # sinh PDF đánh giá & so sánh
│
├── docs/
│   ├── BAO_CAO.md                # báo cáo đầy đủ
│   ├── BAO_CAO.html              # báo cáo HTML (tự sinh)
│   ├── BAO_CAO.docx              # báo cáo Word (tự sinh)
│   ├── DOI_CHIEU_DE_BAI.md       # đối chiếu từng mục của Project3.pdf
│   ├── HUONG_DAN.md              # hướng dẫn chi tiết từng bước
│   ├── QUICKSTART.md             # chạy nhanh 5 phút
│   └── MINH_CHUNG.md             # bằng chứng kiểm thử
│
├── deploy/
│   └── nginx.service             # systemd unit (đúng mục B.3 của đề)
│
└── reports/
    ├── verify-report.json        # kết quả kiểm thử 13/13 (tự sinh)
    ├── audit-remote.json         # kết quả audit đồ án song song
    ├── AUDIT_henrydebserver.md   # đánh giá web Jellyfin của bạn kia
    └── SO_SANH_HAI_DO_AN.md      # bảng so sánh + điểm ước tính
```

---

## 🧪 Kiểm thử tự động

```bash
py -3 scripts/manage.py test          # đầy đủ 12 chức năng
py -3 scripts/verify.py --quick       # chỉ hạ tầng + VOD
```

Script sẽ:

1. Kiểm tra `/healthz` + API.
2. Tạo video mẫu nếu chưa có.
3. `ffprobe` đọc VOD qua RTMP (bằng chứng chức năng 1).
4. Convert + tải playlist/segment HLS (chức năng 2).
5. Đẩy luồng bằng ffmpeg → kiểm tra HLS live (chức năng 3–5).6. Cấu hình restream → kiểm tra file push + mock ingest (chức năng 6–7).
7. Chờ ABR sinh đủ rendition → kiểm tra master playlist (chức năng 8–9).
8. Record 12s → kiểm tra file `.flv` (chức năng 10).
9. Đọc `/stat.xml` + `/api/status` (chức năng 11).
10. Snapshot, Clip, CORS preflight, stub_status (chức năng 12).

Kết quả ghi ra `reports/verify-report.json`.

---

## 🐧 Triển khai thủ công trên Linux (theo tài liệu lab)

Nếu muốn làm đúng từng bước như PDF (không dùng Docker), xem
[`docs/HUONG_DAN.md`](docs/HUONG_DAN.md) — có đầy đủ lệnh `apt`, `wget`,
`./configure`, tạo `nginx.service`, cấu hình `nginx.conf` và kiểm tra.

Tóm tắt:

```bash
sudo apt install -y net-tools git-all build-essential \
  libpcre3 libpcre3-dev libssl-dev zlib1g zlib1g-dev ffmpeg

cd /opt
sudo wget https://nginx.org/download/nginx-1.18.0.tar.gz
sudo wget https://www.openssl.org/source/openssl-1.1.1s.tar.gz
sudo git clone https://github.com/arut/nginx-rtmp-module.git
sudo tar -xzf nginx-1.18.0.tar.gz && sudo tar -xzf openssl-1.1.1s.tar.gz

sudo systemctl stop apache2
sudo groupadd -r nginx
sudo useradd -r -s /sbin/nologin -d /dev/null -g nginx nginx

cd nginx-1.18.0
sudo ./configure --prefix=/usr/local/nginx --user=nginx --group=nginx \
  --with-http_ssl_module --with-http_stub_status_module \
  --add-module=/opt/nginx-rtmp-module \
  --with-openssl=/opt/openssl-1.1.1s
sudo make -j$(nproc) && sudo make install

sudo /usr/local/nginx/sbin/nginx -t
sudo /usr/local/nginx/sbin/nginx
```

Sau đó copy `docker/nginx/nginx.conf` (đã sửa đường dẫn nếu cần) vào
`/usr/local/nginx/conf/nginx.conf`.

---

## 📱 Điện thoại & internet

Chi tiết đầy đủ: [`docs/DI_DONG_INTERNET.md`](docs/DI_DONG_INTERNET.md)

**Xem trên điện thoại cùng Wi-Fi:**

```powershell
Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' }
# → mở http://<IP-LAN>/ trên điện thoại
```

**Mở ra internet (HTTPS + RTMP) bằng ngrok:**

```bash
py -3 scripts/manage.py public
```

```
🌐 Web  : https://<random>.ngrok-free.app/
📡 RTMP : tcp://0.tcp.ap.ngrok.io:<port>/live/<ten>
📱 QR   : https://<random>.ngrok-free.app/qr.html
```

**Cài thành app (PWA):** mở link → **📲 Cài app** (Android) hoặc
**Chia sẻ → Thêm vào MH chính** (iPhone). Có icon ngoài màn hình, chạy toàn
màn hình; service worker cache vỏ app nhưng **không cache** `.m3u8/.ts` để
player không bị đứng hình.

> ⚠️ Link ngrok: ai có link đều xem được, đổi mỗi lần chạy, băng thông giới hạn.
> Chỉ dùng để demo — production cần VPS + tên miền + CDN + xác thực stream key.

---

## 🛠️ Xử lý sự cố

| Triệu chứng | Nguyên nhân & cách sửa |
|---|---|
| **Docker Desktop báo `containerd ... SIGBUS: bus error`** | Ổ ảo/ổ host hết chỗ. Chạy `py -3 scripts/manage.py clean-records`, kiểm tra `Get-PSDrive C`, rồi `wsl --shutdown` + mở lại Docker Desktop. Xem mục Record để bật giới hạn tự dọn |
| Ổ C: còn < 15 GB | Giải phóng dung lượng (bản ghi, image cũ `docker system prune -a`), rồi restart Docker Desktop |
| `docker: unable to start` sau crash | `wsl --shutdown` → mở lại Docker Desktop → chờ 1–2 phút |
| `http://localhost` không mở | `docker compose ps` — container chưa healthy? Xem `docker compose logs streaming` |
| Port 80/1935 bị chiếm | Đổi mapping trong `docker-compose.yml` (vd `8080:80`) |
| ABR chỉ có 1080p | Nguồn nhỏ hơn 1080p → `scale=-2:'min(1080,ih)'` giữ nguyên chiều cao; kiểm tra `docker compose logs streaming` |
| Player báo "no compatible source" | Chưa có luồng live → tab Livestream sẽ trống |
| Record không ra file | Chưa livestream? Record chỉ ghi khi có luồng publish |
| Restream không chạy | URL phải bắt đầu `rtmp://`/`rtmps://`; xem `restream_push.conf` trong container |
| ffmpeg CPU cao | 3 rendition cùng lúc; giảm bằng cách sửa bitrate/scale trong `nginx.conf` |
| `nginx: [emerg] unknown directive "rtmp"` | Module chưa được add khi build — kiểm tra `--add-module` trong Dockerfile |

Xem log:

```bash
docker compose logs -f streaming
docker compose exec streaming tail -f /var/log/nginx/error.log
```

---

## 📚 Tài liệu tham khảo

- [nginx-rtmp-module (arut)](https://github.com/arut/nginx-rtmp-module)
- [Directives của nginx-rtmp](https://github.com/arut/nginx-rtmp-module/wiki/Directives)
- [hls.js](https://github.com/video-dev/hls.js)
- [video.js](https://videojs.com/)
- [OBS Studio](https://obsproject.com/)
- [Larix Broadcaster](https://softvelum.com/larix/)
- [VLC](https://www.videolan.org/vlc/)
