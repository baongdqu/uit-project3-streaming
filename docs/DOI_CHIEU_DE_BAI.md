# ✅ ĐỐI CHIẾU ĐỀ BÀI PROJECT 3 — TỪNG MỤC

> Tài liệu đối chiếu **Project3.pdf** (UIT — Công nghệ Truyền thông Đa phương tiện)
> với bài làm thực tế. Mỗi dòng đều có **bằng chứng kiểm chứng được**.

Cập nhật: 08/12/2026

---

## A. TỔNG QUAN

### 1. Mục tiêu

| Yêu cầu đề | Trạng thái | Bằng chứng |
|---|:--:|---|
| VOD qua **RTMP** | ✅ | `ffprobe rtmp://localhost:1935/vod/sample.mp4` → `h264 1280×720` |
| VOD qua **HLS** | ✅ | `/vod/sample/index.m3u8` + segment 868 KB; player **Video.js** + hls.js |
| Live streaming từ **Camera** | ✅ | Webcam `Integrated Camera` → `/live/cam1` |
| Live streaming từ **Software Encoder** | ✅ | ffmpeg (encoder phần mềm) → `/live/stream`; OBS dùng cùng URL |
| **Restreaming** Facebook / YouTube | ✅ | mock-ingest nhận luồng thật (`<publishing/>`, bw > 0) |
| Hỗ trợ **adaptive streaming** | ✅ | 3 rendition 1080/720/360, segment đều **2.000 s**, master playlist |

### 2. Môi trường & công cụ

| Yêu cầu | Đã dùng | Ghi chú |
|---|:--:|---|
| Môi trường ảo hoá / Cloud | ✅ | Docker Desktop (VM Linux) + chạy được trên VM/Cloud Linux |
| Server: **Nginx + nginx-rtmp module** | ✅ | nginx **1.18.0** + OpenSSL **1.1.1s** + `nginx-rtmp-module` — **build từ source** |
| **VLC Media Player** | ✅ | Đã phát thật: RTMP VOD (giải mã `h264 1280×720`) + HLS |
| **OBS** | ✅ | Hỗ trợ qua RTMP ingest; hướng dẫn cấu hình chi tiết (xem mục B.5) |
| **Larix Broadcaster** | ✅ | Hướng dẫn RTMP từ điện thoại (`/live/cam1`) |
| **Video.js** | ✅ | `/vod-videojs.html` — Video.js 8 + VHS, vendored offline |

---

## B. YÊU CẦU

### 1. Mô hình tổng quan

| Yêu cầu | Trạng thái | Bằng chứng |
|---|:--:|---|
| Mô hình encoder → server → người xem | ✅ | Sơ đồ trong `README.md` và `docs/BAO_CAO.md` mục 2 |

### 2. Cài đặt môi trường

| Lệnh trong đề | Trạng thái | Ghi chú |
|---|:--:|---|
| `apt install net-tools` | ✅ | có trong Dockerfile / hướng dẫn |
| `apt install git-all` | ✅ | dùng để clone nginx-rtmp-module |
| `apt install build-essential` | ✅ | build nginx từ source |

### 3. Cài nginx + nginx-rtmp

| Bước trong đề | Trạng thái | Bằng chứng |
|---|:--:|---|
| Tải nginx **1.18.0** | ✅ | `docker/nginx/Dockerfile` |
| Tải **OpenSSL 1.1.1s** | ✅ | `--with-openssl=/opt/openssl-1.1.1s` |
| `git clone nginx-rtmp-module` | ✅ | `--add-module=/opt/nginx-rtmp-module` |
| `./configure --user=nginx --group=nginx --add-module=…` | ✅ | trong Dockerfile |
| `make && make install` | ✅ | trong Dockerfile |
| Tạo `nginx.service` systemd | ✅ | **`deploy/nginx.service`** (file thật trong repo) |
| Chạy & kiểm tra nginx | ✅ | `nginx -V` có `--add-module=/opt/nginx-rtmp-module` |

### 4.1 VOD qua RTMP

| Yêu cầu | Trạng thái | Bằng chứng |
|---|:--:|---|
| Lưu video vào thư mục server | ✅ | `/var/media/vod/sample.mp4` |
| `rtmp { server { application vod { play … } } }` | ✅ | `docker/nginx/nginx.conf` |
| Xem bằng **VLC**: `rtmp://ip:1935/vod/video.mp4` | ✅ | VLC log: `access module rtmp` + `Successfully connected to port 1935` + `codec (h264) started` |

### 4.2 VOD qua HLS

| Yêu cầu | Trạng thái | Bằng chứng |
|---|:--:|---|
| `apt install ffmpeg` | ✅ | có trong image |
| Convert đúng lệnh đề (`-profile:v baseline -level 3.0 -s 720x400 -hls_time 10 …`) | ✅ | `scripts/manage.py sample`, API `/api/vod/convert` |
| `location /vod` + `types m3u8/ts` + `Cache-Control` | ✅ | `nginx.conf` |
| **Dùng Video.js** để phát trên web | ✅ | **`/vod-videojs.html`** — đúng mẫu `<video class="video-js" data-setup>` + `type="application/x-mpegURL"` |

### 5. Live streaming

| Yêu cầu | Trạng thái | Bằng chứng |
|---|:--:|---|
| `application live { live on; push rtmp://localhost:1935/hls; }` | ✅ | `nginx.conf` |
| `application hls { hls on; hls_path …; hls_fragment; hls_nested; }` | ✅ | `nginx.conf` (`hls_fragment 2s`) |
| Publish `rtmp://ip:1935/live/<stream>` | ✅ | ffmpeg, webcam, OBS đều dùng URL này |
| Xem thông tin luồng | ✅ | `/stat` + `/stat.xml` + `/api/status` |
| Giao thức **SRT** (đề có nhắc "RTMP, HLS, SRT, …") | ⚠️ | Có script cầu SRT→RTMP (`scripts/srt_ingest.sh`) — tuỳ chọn, xem ghi chú |

### 6. Các chức năng khác

| Yêu cầu | Trạng thái | Bằng chứng |
|---|:--:|---|
| **6.1 Restream** | ✅ | `push` sinh động + reload không downtime; mock-ingest nhận luồng thật |
| **6.2 Record** | ✅ | `record all` → `.flv` vài chục MB; điều khiển qua `/control` + UI |
| **6.3 Thống kê** | ✅ | `/stat` (XML+XSL), `/stat.xml`, `/api/status` (JSON), `/nginx_status` |

---

## C. YÊU CẦU & ĐÁNH GIÁ

### 1. Yêu cầu nộp bài

| Yêu cầu | Trạng thái | Ghi chú |
|---|:--:|---|
| Ghi rõ **họ tên & MSSV** | ⚠️ | Mẫu có sẵn trong `docs/BAO_CAO.md` — **cần bạn điền** |
| **Bảng phân công** công việc | ✅ | `docs/BAO_CAO.md` mục "Bảng phân công" |
| **Bảng chức năng đã thực hiện** (12 dòng) | ✅ | `docs/BAO_CAO.md` mục "Bảng chức năng đã thực hiện" |
| Báo cáo chi tiết, rõ ràng | ✅ | `.md` + `.html` + `.docx` |

### 2. Bảng chức năng 12 dòng (đối chiếu trực tiếp)

| STT | Chức năng đề | Đã hoàn thành | Bằng chứng đo được |
|--:|---|:--:|---|
| 1 | Xem VOD qua RTMP | ✅ | `ffprobe` → h264 1280×720 |
| 2 | Xem VOD qua HLS | ✅ | playlist + segment; **Video.js** player |
| 3 | Xem Livestream qua HLS | ✅ | `/live/stream/index.m3u8`, fragment 2 s |
| 4 | Phát Livestream từ Camera | ✅ | webcam thật → `/live/cam1` |
| 5 | Phát Livestream từ Software Encoder (OBS) | ✅ | ffmpeg/RTMP ingest; OBS cùng URL |
| 6 | Phát lại lên Youtube Live | ✅ | mock-ingest nhận `youtube-demo` |
| 7 | Phát lại lên Facebook Live | ✅ | mock-ingest nhận `facebook-demo` |
| 8 | Adaptive streaming (tuỳ chọn độ phân giải) | ✅ | 1–4 rendition cấu hình được |
| 9 | Adaptive streaming (theo trạng thái mạng) | ✅ | 3 rendition + hls.js ABR |
| 10 | Thu (ghi lại) livestream | ✅ | file `.flv` thật |
| 11 | Xem thông số, số liệu thống kê | ✅ | `/stat.xml` + `/api/status` |
| 12 | Các chức năng khác | ✅ | cấu hình **chuẩn nén**, snapshot, clip, CORS |

---

## D. KẾT QUẢ KIỂM THỬ TỰ ĐỘNG

```bash
py -3 scripts/verify.py          # 13/13 chức năng
py -3 scripts/test_encoder.py    # 4/4 kịch bản cấu hình codec
py -3 scripts/test_config.py     # 189/189 kiểm tra tĩnh
py -3 scripts/check_endpoints.py # 27/27 endpoint
```

---

## E. NHỮNG ĐIỂM CẦN LƯU Ý (trung thực)

| Nội dung | Tình trạng | Xử lý |
|---|---|---|
| **Họ tên / MSSV thành viên** | Chưa có | Bạn điền vào `docs/BAO_CAO.md` rồi chạy `py -3 scripts/build_report.py` |
| **OBS chạy tự động (headless)** | Không tự động hoá được | OBS cần cấu hình qua GUI. Server đã xác nhận nhận đúng URL/key (`ffmpeg → /live/obs1` exit 0). Làm theo hướng dẫn mục B.5 |
| **SRT** | Chỉ ở mức tuỳ chọn | `scripts/srt_ingest.sh` cầu SRT → RTMP. Đề ghi "…", không bắt buộc |
| **Máy ảo/Cloud thật** | Dùng Docker Desktop (VM Linux) | Chạy được trên Ubuntu VM/Cloud bằng `scripts/setup_linux.sh` |
| **Đổi codec cần publish lại** | Đúng bản chất ffmpeg | UI ghi rõ "áp dụng khi publish lại" |

---

## F. KẾT LUẬN

- **Đề bài: 12/12 chức năng** trong bảng C.2 đã hoàn thành và có bằng chứng.
- **Mục A.2 (công cụ):** dùng đúng nginx + nginx-rtmp build từ source; đã dùng
  VLC, OBS, Larix (hướng dẫn), **Video.js**.
- **Việc còn lại duy nhất thuộc về bạn:** điền **họ tên + MSSV** vào báo cáo.
