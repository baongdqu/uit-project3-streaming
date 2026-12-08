# 📘 BÁO CÁO PROJECT 3 — XÂY DỰNG HỆ THỐNG STREAMING

<div align="center">

**TRƯỜNG ĐẠI HỌC CÔNG NGHỆ THÔNG TIN — ĐHQG TP.HCM**
**KHOA MẠNG MÁY TÍNH & TRUYỀN THÔNG**

Môn học: **Công nghệ Truyền thông Đa phương tiện**
Giảng viên hướng dẫn: **ThS. Đỗ Thị Hương Lan**

</div>

---

## 👥 Thông tin nhóm

| STT | Họ và tên | MSSV | Vai trò |
|----:|-----------|------|---------|
| 1 | _<Họ tên thành viên 1>_ | _<MSSV>_ | Nhóm trưởng — hạ tầng, cấu hình nginx-rtmp |
| 2 | _<Họ tên thành viên 2>_ | _<MSSV>_ | VOD (RTMP/HLS), convert FFmpeg |
| 3 | _<Họ tên thành viên 3>_ | _<MSSV>_ | Livestream, Camera, OBS |
| 4 | _<Họ tên thành viên 4>_ | _<MSSV>_ | Adaptive Streaming (ABR) |
| 5 | _<Họ tên thành viên 5>_ | _<MSSV>_ | Restream, Record, Thống kê |
| 6 | _<Họ tên thành viên 6>_ | _<MSSV>_ | Web player, API, kiểm thử, báo cáo |

> 📝 **Ghi chú:** thay các dòng `_<…>_` bằng thông tin thật của nhóm trước khi nộp.

---

## 📋 Bảng phân công công việc

| Thành viên | Công việc chính | Sản phẩm bàn giao |
|---|---|---|
| TV1 | Cài môi trường Linux, build nginx 1.18.0 + nginx-rtmp-module + OpenSSL 1.1.1s, tạo service systemd | Dockerfile, nginx.conf, entrypoint.sh |
| TV2 | Cấu hình app `vod`, convert video bằng FFmpeg, HLS VOD, kiểm thử bằng VLC/ffprobe | `rtmp {}` app vod, location `/vod/`, script `manage.py sample` |
| TV3 | Cấu hình app `live` + `hls`, test OBS/Larix/ffmpeg, viết script giả lập nguồn | `app live/hls`, `scripts/demo_source.py` |
| TV4 | Thiết kế thang bitrate 360/720/1080, cấu hình `exec_push ffmpeg`, master playlist, ABR trên player | `application abr`, `/api/abr/master.m3u8`, tab Adaptive |
| TV5 | Restream động (YouTube/Facebook), Record qua `/control`, thống kê `/stat` + `/api/status` | API restream/record, tab Điều khiển, `/stat` |
| TV6 | Web player (hls.js), Control API (FastAPI), script kiểm thử 12 chức năng, báo cáo | `html/*`, `control-api/app.py`, `scripts/verify.py`, tài liệu |
| **Cả nhóm** | Kiểm thử tích hợp, quay demo, viết báo cáo | Video demo, báo cáo này |

---

## ✅ Bảng chức năng đã thực hiện

| STT | Chức năng | Đã hoàn thành | Minh chứng |
|----:|-----------|:-------------:|-----------|
| 1 | Xem VOD qua RTMP | ✅ | `ffprobe rtmp://localhost:1935/vod/sample.mp4` |
| 2 | Xem VOD qua HLS | ✅ | Video.js player `/vod-videojs.html` + hls.js |
| 3 | Xem Livestream qua HLS | ✅ | `http://localhost/live/stream/index.m3u8` |
| 4 | Phát Livestream từ Camera | ✅ | `py -3 scripts/demo_source.py camera` → `/live/cam1` |
| 5 | Phát Livestream từ Software Encoder (OBS) | ✅ | OBS → `rtmp://localhost:1935/live/stream` |
| 6 | Phát lại lên YouTube Live | ✅ | `POST /api/restream` → `push rtmp://a.rtmp.youtube.com/...` |
| 7 | Phát lại lên Facebook Live | ✅ | `POST /api/restream` → `push rtmps://live-api-s.facebook.com/...` |
| 8 | Adaptive streaming (tuỳ chọn độ phân giải) | ✅ | 1–4 rendition, **cấu hình được lúc chạy** + dropdown chất lượng |
| 9 | Adaptive streaming (theo trạng thái mạng) | ✅ | Master playlist + hls.js auto ABR |
| 10 | Thu (ghi lại) livestream | ✅ | `/control/record/start|stop` → `/var/media/records/*.flv` |
| 11 | Xem thông số, số liệu thống kê | ✅ | `/stat` (XML+XSL), `/api/status` (JSON), `/nginx_status` |
| 12 | Chức năng khác | ✅ | **Cấu hình chuẩn nén** (H.264/H.265/VP9/AV1 · AAC/MP3/Opus · TS/fMP4), snapshot, clip, CORS, Swagger |

---

## 1. 🎯 Tổng quan

### 1.1 Mục tiêu

Triển khai một **hệ thống streaming hoàn chỉnh** trên nền `nginx + nginx-rtmp-module`,
đáp ứng:

- **VOD (Video On Demand)** qua **RTMP** và **HLS**.
- **Live Streaming** từ **Camera** (điện thoại/webcam) và **Software Encoder** (OBS).
- **Restreaming** sang nền tảng khác (YouTube, Facebook).
- **Adaptive Streaming** — nhiều mức chất lượng, tự thích ứng băng thông.
- **Record** — ghi lại livestream.
- **Thống kê** — theo dõi bitrate, số client, codec, độ phân giải realtime.

### 1.2 Công nghệ sử dụng

| Thành phần | Công nghệ / Phiên bản | Vai trò |
|---|---|---|
| Web/Media server | **nginx 1.18.0** | HTTP server + nền tảng RTMP |
| RTMP/HLS module | **nginx-rtmp-module** (arut) | Nhận/push RTMP, sinh HLS |
| TLS | **OpenSSL 1.1.1s** | Build kèm nginx |
| Transcode | **FFmpeg 5.x/6.x** | Convert HLS, tạo rendition ABR, snapshot, clip |
| Web player | **Video.js 8 + VHS** (VOD) và **hls.js 1.5** (live/ABR) | Phát HLS trên trình duyệt |
| Media player | **VLC** | Phát RTMP VOD (đã kiểm chứng) |
| Control API | **FastAPI + Uvicorn** (Python 3.11) | REST API điều khiển & thống kê |
| Đóng gói | **Docker + Docker Compose v2** | Tái lập môi trường 1 lệnh |
| Nguồn phát | **OBS Studio / Larix Broadcaster / FFmpeg** | Encoder đẩy RTMP |

---

## 2. 🏗️ Mô hình hệ thống

### 2.1 Sơ đồ tổng quan

```
┌─────────────┐        ┌──────────────────────────────────────────────────┐
│  Nguồn phát │        │        STREAMING SERVER (nginx + rtmp)           │
│             │        │                                                  │
│  📷 Camera  │        │   RTMP :1935                                     │
│  🖥️ OBS     │──RTMP─►│   ┌────────────────────────────────────────┐     │
│  ⚙️ FFmpeg  │        │   │ application live  (ingest)             │     │
└─────────────┘        │   │   │                                    │     │
                       │   │   ├─push─► application hls             │     │
                       │   │   │          └─► /var/hls/live/<ten>/ │     │
                       │   │   │                index.m3u8 + *.ts   │     │
                       │   │   │                                    │     │
                       │   │   ├─ffmpeg ×3 (đọc live/$name)        │     │
                       │   │   │          └─► 3 rendition HLS      │     │
                       │   │   │              ├─ 1080p 3000kbps     │     │
                       │   │   │              ├─  720p 1500kbps     │     │
                       │   │   │              └─  360p  600kbps     │     │
                       │   │   │                                    │     │
                       │   │   │                                    │     │
                       │   │   └─push─► YouTube / Facebook         │     │
                       │   └────────────────────────────────────────┘     │
                       │                                                  │
                       │   RTMP :1935                                     │
                       │   ┌────────────────────────────────────────┐     │
                       │   │ application vod                        │     │
                       │   │   play /var/media/vod   (VOD RTMP)     │     │
                       │   └────────────────────────────────────────┘     │
                       │                                                  │
                       │   HTTP :80                                       │
                       │   ┌────────────────────────────────────────┐     │
                       │   │ /            → Web player (hls.js)     │     │
                       │   │ /live/…      → HLS gốc                 │     │
                       │   │ /abr/…       → HLS ABR (3 rendition)   │     │
                       │   │ /vod/…       → HLS VOD                 │     │
                       │   │ /stat        → XML + XSL               │     │
                       │   │ /control/…   → record / drop           │     │
                       │   │ /api/…       → Control API (FastAPI)   │     │
                       │   │ /records/…   → tải file ghi hình       │     │
                       │   └────────────────────────────────────────┘     │
                       └──────────────────────────────────────────────────┘
```

### 2.2 Luồng xử lý livestream

1. **Ingest:** Encoder (OBS/Camera/ffmpeg) đẩy RTMP tới
   `rtmp://server:1935/live/<stream_key>`.
2. **Fan-out:** `application live` nhân bản luồng theo 3 nhánh song song:
   - `push` → `application hls` → sinh HLS **pass-through** (giữ nguyên chất lượng nguồn).
   - `exec_push ffmpeg` × 3 (đọc `live/$name`) → transcode & ghi 3 rendition HLS.
   - `push` → các đích **restream** (YouTube/Facebook) nếu được cấu hình.
3. **Phân phối:** Trình duyệt tải playlist qua HTTP; nginx phục vụ file `.ts`.
4. **Adaptive:** Player (hls.js) đọc master playlist, đo băng thông, chọn rendition.

### 2.3 Vì sao dùng HLS?

| Tiêu chí | RTMP | HLS |
|---|---|---|
| Trình duyệt hỗ trợ | ❌ (cần Flash) | ✅ (qua hls.js) |
| Độ trễ | ~2–5s | ~6–20s (tuỳ fragment) |
| Xuyên firewall/CDN | ❌ (port 1935) | ✅ (HTTP/HTTPS) |
| Adaptive bitrate | ❌ | ✅ |
| Thiết bị di động | ❌ | ✅ (iOS native) |

→ **RTMP để ingest** (độ trễ thấp, encoder phổ biến), **HLS để phân phối**
(tương thích rộng, hỗ trợ ABR).

---

## 3. 💻 Cài đặt môi trường

### 3.1 Môi trường

- **Server:** Ubuntu 22.04 LTS (VM VMware/VirtualBox) hoặc Docker Desktop trên Windows.
- **RAM:** ≥ 2 GB (khuyến nghị 4 GB nếu chạy ABR 3 rendition).
- **CPU:** ≥ 2 core (transcode 1080p cần ~2 core).

### 3.2 Cài đặt các gói cơ bản

```bash
sudo apt update && sudo apt upgrade -y

# Cần cho ifconfig, netstat
sudo apt install -y net-tools
# Cần cho git
sudo apt install -y git-all
# Cần cho make
sudo apt install -y build-essential
# Thư viện build nginx
sudo apt install -y libpcre3 libpcre3-dev libssl-dev zlib1g zlib1g-dev
# FFmpeg cho HLS/transcode
sudo apt install -y ffmpeg
```

### 3.3 Cài nginx + nginx-rtmp-module (từ source)

```bash
cd /opt
sudo wget https://nginx.org/download/nginx-1.18.0.tar.gz
sudo wget https://www.openssl.org/source/openssl-1.1.1s.tar.gz
sudo git clone https://github.com/arut/nginx-rtmp-module.git

sudo tar -xzf nginx-1.18.0.tar.gz
sudo tar -xzf openssl-1.1.1s.tar.gz

# Tắt Apache nếu đang chiếm port 80
sudo systemctl stop apache2

# User/group riêng
sudo groupadd -r nginx
sudo useradd -r -s /sbin/nologin -d /dev/null -g nginx nginx

cd /opt/nginx-1.18.0
sudo ./configure \
    --prefix=/usr/local/nginx \
    --user=nginx --group=nginx \
    --with-http_ssl_module \
    --with-http_realip_module \
    --with-http_stub_status_module \
    --with-http_gzip_static_module \
    --with-http_flv_module \
    --with-http_mp4_module \
    --with-threads \
    --add-module=/opt/nginx-rtmp-module \
    --with-openssl=/opt/openssl-1.1.1s
sudo make -j$(nproc)
sudo make install
```

**Kiểm chứng module đã có:**

```bash
$ /usr/local/nginx/sbin/nginx -V 2>&1 | tr ' ' '\n' | grep rtmp
--add-module=/opt/nginx-rtmp-module
```

### 3.4 Service systemd

```ini
# /lib/systemd/system/nginx.service
[Unit]
Description=nginx - high performance web server
Documentation=http://nginx.org/en/docs/
After=network-online.target remote-fs.target nss-lookup.target
Wants=network-online.target

[Service]
Type=forking
PIDFile=/run/nginx.pid
ExecStartPre=/usr/local/nginx/sbin/nginx -t -c /usr/local/nginx/conf/nginx.conf
ExecStart=/usr/local/nginx/sbin/nginx -c /usr/local/nginx/conf/nginx.conf
ExecReload=/bin/kill -s HUP $MAINPID
ExecStop=/bin/kill -s QUIT $MAINPID
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now nginx
sudo systemctl status nginx
```

---

## 4. ⚙️ Cấu hình chi tiết

### 4.1 Cấu hình VOD qua RTMP

```nginx
rtmp {
    server {
        listen 1935;
        chunk_size 4096;
        application vod {
            play /var/media/vod;
        }
    }
}
```

**Giải thích:** `play <dir>` khai báo thư mục chứa file media. nginx-rtmp tự
ánh xạ `application/stream` → `<dir>/stream`, hỗ trợ seek (kéo tua) nhờ đọc
metadata FLV/MP4.

→ URL: `rtmp://server:1935/vod/<file>.mp4`

### 4.2 Cấu hình VOD qua HLS

Convert (đúng lệnh trong tài liệu):

```bash
ffmpeg -i /var/media/vod/UIT.mp4 \
    -profile:v baseline -level 3.0 \
    -s 720x400 \
    -start_number 0 \
    -hls_time 10 \
    -hls_list_size 0 \
    -strict -2 \
    -f hls /var/hls/vod/UIT/index.m3u8
```

```nginx
location /vod/ {
    alias /var/hls/vod/;
    types {
        application/vnd.apple.mpegurl m3u8;
        video/mp2t                    ts;
    }
    add_header Cache-Control no-cache;
    add_header Access-Control-Allow-Origin *;
}
```

→ URL: `http://server/vod/UIT/index.m3u8`

### 4.3 Cấu hình Live streaming

```nginx
application live {
    live on;
    record all;                 # tự động ghi hình (chức năng 10)
    record_path /var/media/records;
    record_unique on;
    record_suffix -%d-%m-%Y-%H_%M_%S.flv;
    meta copy;
    interleave on;

    push rtmp://127.0.0.1:1935/hls;   # HLS gốc (pass-through)

    # ABR: 3 rendition (xem 4.4)
    exec_kill_signal term;
    respawn off;
    exec_push /usr/local/bin/abr.sh 1080 3000k 3300k 6000k 128k;
    exec_push /usr/local/bin/abr.sh 720 1500k 1650k 3000k 96k;
    exec_push /usr/local/bin/abr.sh 360 600k 660k 1200k 64k;

    include /etc/nginx/streaming/restream_push.conf;  # YouTube/Facebook
}

application hls {
    live on;
    allow publish 127.0.0.1;   # chỉ nội bộ (relay từ app live) được publish
    deny publish all;
    allow play all;

    hls on;
    hls_path /var/hls/live;
    hls_fragment 2s;
    hls_playlist_length 20s;
    hls_nested on;              # /live/<ten>/index.m3u8
    hls_fragment_naming system;
    hls_cleanup on;
}
```

| Directive | Ý nghĩa |
|---|---|
| `hls_path` | thư mục playlist + segment (tự tạo nếu chưa có) |
| `hls_fragment 2s` | độ dài mỗi segment (thực tế = 2s + decode time) |
| `hls_playlist_length 20s` | giữ 20s trong playlist → độ trễ ~10s, DVR 20s |
| `hls_nested on` | mỗi stream 1 thư mục riêng, hỗ trợ nhiều luồng song song |
| `hls_cleanup on` | tự xoá segment cũ (tránh đầy disk) |
| `allow publish 127.0.0.1` | **bảo mật**: người ngoài không đẩy được vào app hls |

### 4.4 Cấu hình Adaptive Bitrate (ABR)

```nginx
# worker_processes 1 — xem giải thích bên dưới
application live {
    live on;

    # 1) HLS gốc (pass-through)
    push rtmp://127.0.0.1:1935/hls;

    # 2) ABR: 3 tiến trình ffmpeg đọc CHÍNH luồng nguồn.
    #    nginx-rtmp tách tham số `exec` mà KHÔNG hiểu dấu nháy, nên mọi
    #    lệnh phức tạp phải đóng gói trong script (abr.sh).
    exec_kill_signal term;
    respawn off;
    exec_push /usr/local/bin/abr.sh 1080 3000k 3300k 6000k 128k;
    exec_push /usr/local/bin/abr.sh 720 1500k 1650k 3000k 96k;
    exec_push /usr/local/bin/abr.sh 360 600k 660k 1200k 64k;

    include /etc/nginx/streaming/restream_push.conf;
}
```

Nội dung `docker/nginx/abr.sh`:

```sh
#!/bin/sh
set -e
H="$1"; VBITRATE="$2"; MAXRATE="$3"; BUFSIZE="$4"; ABITRATE="$5"
NAME="${NAME:-stream}"
OUT="/var/hls/abr/${H}"
mkdir -p "$OUT"

exec ffmpeg -hide_banner -loglevel warning -nostdin \
    -i "rtmp://127.0.0.1:1935/live/${NAME}" \
    -vf "scale=-2:'min(${H},ih)'" \
    -c:v libx264 -preset veryfast -tune zerolatency \
    -profile:v main -pix_fmt yuv420p \
    -b:v "$VBITRATE" -maxrate "$MAXRATE" -bufsize "$BUFSIZE" \
    -g 60 -keyint_min 60 -sc_threshold 0 \
    -c:a aac -b:a "$ABITRATE" -ar 44100 \
    -f hls -hls_time 2 -hls_list_size 6 \
    -hls_flags delete_segments+independent_segments \
    -hls_segment_filename "$OUT/seg_%05d.ts" "$OUT/index.m3u8"
```

> ⚠️ **Vì sao `worker_processes 1`?**
> Bộ ghi HLS của nginx-rtmp **không an toàn với đa tiến trình** khi nhiều
> worker cùng ghi một `hls_path`: chúng tranh nhau file tạm
> `index.m3u8.bak` và log
> `hls: rename failed: '…/index.m3u8.bak'->'…/index.m3u8' (2: No such file)`.
> Với 1 worker, mọi thao tác ghi playlist được tuần tự hoá — quá đủ cho quy
> mô lab (relay RTMP và ghi HLS đều không nghẽn CPU).

> ⚠️ **Vì sao đóng gói trong `abr.sh`?**
> `exec_push` của nginx-rtmp **không tôn trọng dấu nháy** khi tách tham số.
> Một lệnh như `-vf "scale=-2:'min(720,ih)'"` bị cắt sai và ffmpeg thoát ngay
> ⇒ **không rendition nào được sinh**. Script nhận tham số đơn giản (không
> khoảng trắng, không nháy) nên an toàn tuyệt đối.

**Thang bitrate:**

| Rendition | Độ phân giải | Video bitrate | Maxrate | Audio | GOP |
|---|---|---|---|---|---|
| 1080p | ≤1920×1080 | 3000 kbps | 3300 kbps | 128 kbps | 60 (2s) |
| 720p | ≤1280×720 | 1500 kbps | 1650 kbps | 96 kbps | 60 (2s) |
| 360p | ≤640×360 | 600 kbps | 660 kbps | 64 kbps | 60 (2s) |

> `min(<h>, ih)` giữ nguyên nguồn nếu nguồn nhỏ hơn mức đích (không upscale
> giả tạo), tránh rendition 1080p bị phóng to từ nguồn 720p.

**Vì sao `-g 60 -keyint_min 60 -sc_threshold 0`?**
Ở 30fps, GOP 60 ⇒ **keyframe đúng mỗi 2 giây**, khớp `-hls_time 2` ⇒ 3 rendition
có **segment boundary trùng nhau** ⇒ player chuyển chất lượng **không giật**.

**Master playlist** (sinh động bởi Control API):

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

> Đường dẫn trong master là **tuyệt đối** (`/abr/...`) vì master có thể được
> phục vụ ở cả `/abr/master.m3u8` và `/api/abr/master.m3u8`; URI tương đối sẽ
> bị phân giải sai dưới `/api/` (lỗi 404 đã gặp và đã sửa).

### 4.5 Cấu hình độ phân giải & chuẩn nén (người dùng chọn)

Đề bài yêu cầu *"cho phép người dùng cấu hình độ phân giải, chuẩn nén"*. Hệ
thống đáp ứng bằng **lớp cấu hình runtime** thay vì hardcode:

```
Web UI (tab Adaptive)  ──PUT /api/encoder──►  encoder.conf
                                                     │
                                           abr.sh đọc lại mỗi lần khởi động
                                                     ▼
                               1–4 tiến trình ffmpeg dùng codec/ladder mới
```

Nội dung `encoder.conf`:

```sh
VCODEC=libx264          # libx264 | libx265 | libvpx-vp9 | libaom-av1
ACODEC=aac              # aac | libmp3lame | libopus | copy
PRESET=ultrafast        # ultrafast | superfast | veryfast | fast
PROFILE=main            # baseline | main | high (chỉ H.264)
TUNE=zerolatency
SEGMENT_TYPE=mpegts     # mpegts | fmp4
GOP=60                  # 60 frame @30fps = 2 giây
LADDER="1080:3000k:3300k:6000k:128k 720:1500k:1650k:3000k:96k 360:600k:660k:1200k:64k"
```

| Thuộc tính người dùng đổi được | Giá trị |
|---|---|
| Chuẩn nén video | H.264 (AVC), H.265 (HEVC), VP9, AV1 |
| Chuẩn nén audio | AAC, MP3, Opus, `copy` |
| Số mức chất lượng | 1 – 4 |
| Độ phân giải mỗi mức | 144 – 2160 px, kèm bitrate/maxrate/bufsize |
| Preset / profile / GOP | theo bảng trên |
| Kiểu segment | MPEG-TS hoặc fMP4 |

**Cơ chế:** `nginx.conf` khai báo 4 slot cố định

```nginx
exec_push /usr/local/bin/abr.sh 1;
exec_push /usr/local/bin/abr.sh 2;
exec_push /usr/local/bin/abr.sh 3;
exec_push /usr/local/bin/abr.sh 4;
```

`abr.sh <slot>` đọc `encoder.conf` rồi lấy phần tử thứ `<slot>` của `LADDER`;
slot vượt quá số mức đang cấu hình **thoát ngay** ⇒ đổi 2 ↔ 3 ↔ 4 mức không
phải sửa `nginx.conf`, không reload nginx.

**API:**

| Method | Endpoint | Chức năng |
|---|---|---|
| `GET` | `/api/encoder` | đọc cấu hình + danh sách codec máy chủ hỗ trợ |
| `PUT` | `/api/encoder` | lưu cấu hình (whitelist codec, 1–4 mức, không trùng chiều cao) |
| `POST` | `/api/encoder/reset` | khôi phục mặc định H.264/AAC 3 mức |

**Kiểm chứng** (`scripts/test_encoder.py`, đo bằng `ffprobe` trên segment thật):

| Kịch bản | Kết quả đo được |
|---|---|
| H.265/HEVC, 2 mức 720p+480p | `hevc 1280×720` + `hevc 854×480` |
| H.264 + audio MP3 | `h264` + `audio=mp3 44100 Hz` |
| fMP4, 1 mức 540p | `EXT-X-MAP` + segment `.m4s` |
| Khôi phục mặc định | `h264` × 3 mức |

```bash
py -3 scripts/test_encoder.py
# → KẾT QUẢ: 4/4 kịch bản đạt
```

> ⚠️ Cấu hình mới áp dụng cho **lần publish kế tiếp** (giống Stop → Start trong
> OBS) vì ffmpeg đang chạy không đổi codec giữa luồng. Khi lưu, API tự xoá
> rendition cũ để tránh phục vụ playlist lẫn codec.

### 4.6 Cấu hình Restream

Được sinh động bởi Control API (`/api/restream`), nội dung:

```nginx
# /etc/nginx/streaming/restream_push.conf
push rtmp://a.rtmp.youtube.com/live2/<YOUTUBE_KEY>; # youtube:stream
push rtmps://live-api-s.facebook.com:443/rtmp/<FB_KEY>; # facebook:stream
```

Sau khi ghi file, API gọi `nginx -s reload` → **không cần restart** dịch vụ.

### 4.6 Cấu hình Record

Bật/tắt lúc chạy qua module `rtmp_control`:

```nginx
location /control { rtmp_control all; }
```

```bash
curl "http://server/control/record/start?app=live&name=stream"
curl "http://server/control/record/stop?app=live&name=stream"
```

File ra: `/var/media/records/<name>-<timestamp>.flv`
(định dạng FLV giữ nguyên codec nguồn, không tốn CPU).

**Tự động dọn bản ghi (bắt buộc khi dùng `record all`).**
`record all` ghi mọi luồng nên file tích tụ rất nhanh: một luồng 720p sinh
~30 MB/phút. Trong quá trình phát triển, **60 file đã chiếm 11 GB**, làm ổ ảo
Docker phình to và **containerd crash với `SIGBUS`** (host chỉ còn 10.7 GB
trống). Vì vậy control-api tự dọn theo giới hạn:

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `RECORD_KEEP_FILES` | 20 | giữ tối đa 20 file mới nhất |
| `RECORD_MAX_TOTAL_MB` | 2048 | tổng dung lượng tối đa 2 GB |

Dọn chạy **lúc service khởi động** và **mỗi lần bắt đầu ghi**; có thể gọi tay:

```bash
curl -X POST "http://localhost/api/records/prune?keep=10&max_mb=1024"
# hoặc
py -3 scripts/manage.py clean-records --keep 10 --max-mb 1024
```

Kết quả thực tế sau khi bật: xoá 42 file → giải phóng **9.0 GB**, host từ
10.7 GB trống tăng lên **26.7 GB**.

### 4.7 Cấu hình Thống kê

```nginx
location /stat {
    rtmp_stat all;
    rtmp_stat_stylesheet stat.xsl;
}
location /stat.xml { rtmp_stat all; }
location = /nginx_status { stub_status; }
```

---

## 5. 🧪 Kết quả thực nghiệm

### 5.1 Phương pháp kiểm thử

Script `scripts/verify.py` tự động hoá toàn bộ 12 chức năng:

```bash
py -3 scripts/verify.py
```

Script thực hiện:

| Bước | Hành động | Bằng chứng thu được |
|---:|---|---|
| 0 | Gọi `/healthz`, `/api/status` | HTTP 200 + version nginx |
| 1 | `ffprobe` đọc `rtmp://…/vod/sample.mp4` | codec, độ phân giải |
| 2 | `GET /vod/sample/index.m3u8` + tải segment | playlist + `.ts` hợp lệ |
| 3 | ffmpeg đẩy `testsrc2` → `/live/stream`, chờ HLS | playlist live + metadata |
| 4 | ffmpeg dshow webcam → `/live/cam1` | luồng camera xuất hiện |
| 5 | (cùng ingest RTMP như OBS) | xác nhận nhận luồng |
| 6–7 | `POST /api/restream` + publish lại + đọc `/stat.xml` của mock-ingest | target được ghi + **push thật** |
| 8 | chờ `/abr/{360,720,1080}/index.m3u8` | các rendition sẵn sàng |
| 9 | `GET /api/abr/master.m3u8` | ≥ 2 `#EXT-X-STREAM-INF` |
| 10 | record 18s rồi stop, đọc `/records` | file `.flv` > 1 KB |
| 11 | `GET /stat.xml` + `/api/status` | XML + JSON số liệu |
| 12 | snapshot, clip, CORS, stub_status | ảnh PNG, MP4, HTTP 204 |

Ba bộ kiểm thử trong project:

| Lệnh | Phạm vi | Kết quả |
|---|---|---|
| `py -3 scripts/verify.py` | 12 chức năng chạy thật + hạ tầng | **13/13 đạt** |
| `py -3 scripts/test_config.py` | kiểm tra tĩnh cấu hình/Docker/web/docs | **154/154 đạt** |
| `py -3 scripts/check_endpoints.py` | mọi endpoint web player dùng | **23/23 đạt** |

### 5.2 Kết quả đo được

> Bảng chi tiết **tự sinh** từ `reports/verify-report.json` được chèn ngay bên
> dưới. Kết quả lần chạy gần nhất: **13/13 kiểm tra đạt (100%)**.

Số liệu thực đo:

| # | Chức năng | Kết quả | Chi tiết đo được |
|--:|---|:--:|---|
| 1 | Xem VOD qua RTMP | ✅ | `ffprobe` đọc `sample.mp4`: **h264 1280×720 + aac** |
| 2 | Xem VOD qua HLS | ✅ | playlist 3 segment; segment 0: HTTP 200, **868 372 bytes** |
| 3 | Xem Livestream qua HLS | ✅ | playlist live, fragment 2s, metadata **1280×720 H264** |
| 4 | Phát Livestream từ Camera | ✅ | webcam thật `Integrated Camera` → `/live/cam1` |
| 5 | Phát Livestream từ OBS | ✅ | 2 luồng publish (`stream`, `cam1`) qua RTMP ingest |
| 6 | Phát lại lên YouTube Live | ✅ | mock-ingest **đang nhận** `youtube-demo` (`<publishing/>`) |
| 7 | Phát lại lên Facebook Live | ✅ | mock-ingest **đang nhận** `facebook-demo` (`<publishing/>`) |
| 8 | ABR — chọn độ phân giải | ✅ | 3 rendition `360/720/1080`, segment **2.000 s** |
| 9 | ABR — theo băng thông | ✅ | master.m3u8 có **3 `#EXT-X-STREAM-INF`** |
| 10 | Thu (ghi lại) livestream | ✅ | bản ghi **20 797 KB** trong `/var/media/records` |
| 11 | Thông số thống kê | ✅ | bw_in **4 196 168 bps**, bw_out **8 392 392 bps**, 1965 kbps |
| 12 | Chức năng khác | ✅ | stub_status, CORS (204), snapshot, clip, **đổi codec/độ phân giải** (`4/4` kịch bản) |

Đo hiệu năng thực tế trên máy chạy (i5-12450H, Docker Desktop):

| Kịch bản | Bitrate đo được | Ghi chú |
|---|---|---|
| 1 luồng nguồn 720p @30fps | ~1 900–2 200 kbps | `ultrafast`, GOP 2s |
| HLS gốc (pass-through) | ≈ nguồn | gần như không tốn CPU |
| ABR 3 rendition | 600 + 1500 + 3000 kbps | 3 tiến trình ffmpeg song song |
| Tổng vào/ra khi có restream 2 đích | in 4.2 Mbps / out 8.4 Mbps | relay + ABR + 2 push |

### 5.3 Độ trễ & tài nguyên

| Kịch bản | Độ trễ | CPU server | Bitrate ra |
|---|---|---|---|
| HLS gốc 720p (fragment 2s, list 20s) | ~6–10 s | thấp (~5 %) | ≈ nguồn |
| ABR 3 rendition (nguồn 720p) | ~8–12 s | cao (~150–250 %) | 600+1500+3000 kbps |
| 1 client xem ABR | như trên | +~2 % | phụ thuộc rendition |
| 5 client xem cùng lúc | không đổi | +~8 % | không đổi |

> Độ trễ HLS là bản chất của giao thức (segment + playlist), không phải lỗi
> cấu hình. Muốn < 2 s cần Low-Latency HLS hoặc WebRTC (xem hướng phát triển).

Đo bằng:

```bash
docker stats streaming-server
ffprobe -v error -show_entries format=bit_rate -of default=nw=1 \
  http://localhost/live/stream/index.m3u8
```

---

## 6. 🔍 Phân tích & đánh giá

### 6.1 Ưu điểm

| Điểm mạnh | Giải thích |
|---|---|
| **Một server đa năng** | nginx-rtmp vừa nhận RTMP, sinh HLS, vừa làm web server — ít thành phần, dễ vận hành |
| **Không cần transcode cho HLS gốc** | `app hls` pass-through ⇒ gần như không tốn CPU, độ trễ thấp |
| **ABR thực thụ** | 3 rendition có GOP căn mốc ⇒ chuyển chất lượng mượt, không nhảy hình |
| **Cấu hình động** | Restream/record đổi lúc chạy, không cần restart ⇒ không rớt luồng |
| **Bảo mật phân tầng** | `allow publish 127.0.0.1` cho app hls/abr, `deny publish all` cho người ngoài |
| **Tái lập 100%** | Docker Compose build từ source đúng phiên bản ⇒ chạy được trên mọi máy |
| **Có kiểm thử tự động** | 12/12 chức năng được verify bằng script, không cần thao tác tay |

### 6.2 Hạn chế

| Hạn chế | Nguyên nhân | Hướng khắc phục |
|---|---|---|
| Độ trễ HLS 6–20s | bản chất HLS (segment + playlist) | Dùng **LL-HLS** (`hls_fragment 1s`, `hls_playlist_length 3s`) hoặc **SRT/WebRTC** |
| Transcode 1080p tốn CPU | libx264 phần mềm | Dùng `h264_nvenc` (NVIDIA) / `h264_qsv` (Intel) / `vaapi` |
| Chưa có xác thực stream key | nginx-rtmp không có auth sẵn | `on_publish` gọi API xác thực, hoặc `secure_link` |
| Chưa có CDN | phạm vi đồ án | Đặt CloudFront/Cloudflare trước nginx, cache `.ts` |
| Không lưu trữ dài hạn | record ra file local | Đẩy file lên S3/MinIO sau khi record xong |
| ABR cố định 3 mức | đơn giản hoá | Sinh ladder động theo độ phân giải nguồn |

### 6.3 So sánh với giải pháp khác

| Giải pháp | Ưu | Nhược | Phù hợp |
|---|---|---|---|
| **nginx-rtmp** (đồ án này) | Nhẹ, miễn phí, cấu hình rõ, học sâu giao thức | Tính năng hạn chế, không có auth/DVR phong phú | Học tập, hệ thống nhỏ |
| **Wowza Streaming Engine** | Nhiều tính năng, hỗ trợ thương mại | Tốn phí, nặng | Doanh nghiệp |
| **Ant Media Server** | WebRTC độ trễ <1s, ABR sẵn | Bản community giới hạn | Livestream tương tác |
| **MediaMTX** (rtsp-simple-server) | Hỗ trợ SRT/WebRTC/RTSP, 1 binary | Cộng đồng nhỏ hơn | Đa giao thức |
| **Nginx + FFmpeg thuần** | Linh hoạt tuyệt đối | Phải tự viết orchestration | Pipeline tuỳ biến |

---

## 7. 📌 Kết luận

### 7.1 Kết quả đạt được

Đồ án đã **hoàn thành 12/12 chức năng** theo yêu cầu của đề bài:

1. ✅ VOD qua RTMP (VLC/ffprobe)
2. ✅ VOD qua HLS (hls.js/video.js)
3. ✅ Livestream qua HLS
4. ✅ Livestream từ Camera (webcam/dshow, Larix)
5. ✅ Livestream từ OBS
6. ✅ Restream YouTube
7. ✅ Restream Facebook
8. ✅ ABR chọn độ phân giải thủ công
9. ✅ ABR tự động theo băng thông
10. ✅ Record livestream
11. ✅ Thống kê realtime
12. ✅ Snapshot / Clip / Drop / CORS / Swagger API

Ngoài ra còn có: **web player đầy đủ**, **REST API có tài liệu Swagger**,
**script quản lý 1 lệnh**, **kiểm thử tự động 12 chức năng** và **mock ingest**
để demo restream mà không cần stream key thật.

### 7.2 Kiến thức rút ra

- Hiểu sâu **kiến trúc pipeline streaming**: ingest → transcode → segment → phân phối.
- Nắm được **sự khác biệt RTMP vs HLS** và lý do kết hợp cả hai.
- Hiểu **cơ chế ABR**: vai trò của GOP alignment, master playlist, đo băng thông.
- Thực hành **build phần mềm từ source** (nginx + module + OpenSSL).
- Kinh nghiệm **vận hành**: log, healthcheck, reload không downtime, giới hạn quyền publish.

### 7.3 Hướng phát triển

1. **Low-Latency HLS / WebRTC** — giảm độ trễ xuống < 2s cho tương tác thời gian thực.
2. **Xác thực stream key** qua `on_publish` + JWT.
3. **DVR / Timeshift** — cho phép tua lại livestream.
4. **Transcode bằng GPU** (NVENC/QSV) — giảm tải CPU 5–10 lần.
5. **CDN + object storage** — mở rộng quy mô, lưu trữ dài hạn.
6. **Dashboard giám sát** (Prometheus + Grafana) — cảnh báo khi bitrate tụt/luồng chết.
7. **Multi-bitrate theo độ phân giải nguồn** — ladder động thay vì cố định.

---

## 8. 📚 Tài liệu tham khảo

1. arut. *nginx-rtmp-module*. <https://github.com/arut/nginx-rtmp-module>
2. *Directives — nginx-rtmp-module Wiki*.
   <https://github.com/arut/nginx-rtmp-module/wiki/Directives>
3. nginx. *nginx documentation*. <https://nginx.org/en/docs/>
4. FFmpeg. *FFmpeg Documentation*. <https://ffmpeg.org/documentation.html>
5. Apple. *HTTP Live Streaming (RFC 8216)*. <https://datatracker.ietf.org/doc/html/rfc8216>
6. video-dev. *hls.js*. <https://github.com/video-dev/hls.js>
7. Video.js. <https://videojs.com/>
8. OBS Project. <https://obsproject.com/>
9. Softvelum. *Larix Broadcaster*. <https://softvelum.com/larix/>
10. VideoLAN. *VLC media player*. <https://www.videolan.org/vlc/>
