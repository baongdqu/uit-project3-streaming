# 📘 Hướng dẫn chi tiết — Xây dựng Hệ thống Streaming

> Tài liệu này hướng dẫn **từng bước** theo đúng trình tự trong `Project3.pdf`,
> kèm giải thích cấu hình, cách kiểm chứng và ảnh chụp kết quả cần nộp.

---

## 📑 Mục lục

- [Phần A — Chuẩn bị môi trường](#phần-a--chuẩn-bị-môi-trường)
- [Phần B — Cài nginx + nginx-rtmp-module](#phần-b--cài-nginx--nginx-rtmp-module)
- [Phần C — VOD qua RTMP](#phần-c--vod-qua-rtmp)
- [Phần D — VOD qua HLS](#phần-d--vod-qua-hls)
- [Phần E — Live streaming](#phần-e--live-streaming)
- [Phần F — Restream](#phần-f--restream)
- [Phần G — Record](#phần-g--record)
- [Phần H — Thống kê](#phần-h--thống-kê)
- [Phần I — Adaptive Streaming (ABR)](#phần-i--adaptive-streaming-abr)
- [Phần J — Chạy bằng Docker (khuyến nghị)](#phần-j--chạy-bằng-docker-khuyến-nghị)

---

## Phần A — Chuẩn bị môi trường

Giả sử Streaming Server chạy **Ubuntu 20.04/22.04** (hoặc VM trên
VMware/VirtualBox, hoặc Cloud Azure/AWS).

```bash
# Cập nhật hệ thống
sudo apt update && sudo apt upgrade -y

# 1) net-tools — cần cho ifconfig, netstat
sudo apt install -y net-tools

# 2) git — cần để clone nginx-rtmp-module
sudo apt install -y git-all

# 3) build-essential — cần cho make, gcc
sudo apt install -y build-essential

# 4) Thư viện phụ thuộc khi build nginx
sudo apt install -y libpcre3 libpcre3-dev libssl-dev zlib1g zlib1g-dev

# 5) FFmpeg — cần để convert HLS và transcode ABR
sudo apt install -y ffmpeg

# Kiểm tra
ifconfig -a
git --version
make --version
ffmpeg -version | head -1
```

**Kết quả mong đợi:** các lệnh in ra phiên bản, không có lỗi.

> 💡 **Lưu ý:** nếu dùng Ubuntu 22.04+, `libssl-dev` là OpenSSL 3.x. nginx 1.18
> cần OpenSSL 1.1.1 nên ta build kèm OpenSSL 1.1.1s từ source (bước B).

---

## Phần B — Cài nginx + nginx-rtmp-module

### Bước 1. Tải nginx và nginx-rtmp

```bash
cd /opt

# nginx 1.18.0 (đúng phiên bản tài liệu khuyến nghị)
sudo wget https://nginx.org/download/nginx-1.18.0.tar.gz

# OpenSSL 1.1.1s
sudo wget https://www.openssl.org/source/openssl-1.1.1s.tar.gz

# module RTMP
sudo git clone https://github.com/arut/nginx-rtmp-module.git
```

Kiểm tra đã tải đủ:

```bash
ls -lh /opt/*.tar.gz
ls /opt/nginx-rtmp-module | head
```

### Bước 2. Giải nén

```bash
cd /opt
sudo tar -xzf nginx-1.18.0.tar.gz
sudo tar -xzf openssl-1.1.1s.tar.gz
```

### Bước 3. Cấu hình, biên dịch, cài đặt

```bash
# Kiểm tra & tắt Web Server đang chạy (Apache chiếm port 80)
sudo systemctl stop apache2
sudo systemctl disable apache2

# Tạo group + user riêng cho nginx
sudo groupadd -r nginx
sudo useradd -r -s /sbin/nologin -d /dev/null -g nginx nginx

# Cấu hình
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

# Biên dịch (dùng nhiều core cho nhanh)
sudo make -j$(nproc)

# Cài đặt
sudo make install
```

**Dấu hiệu thành công:** cuối output có dòng

```
test -d '/usr/local/nginx/logs' || mkdir -p '/usr/local/nginx/logs'
```

và file `/usr/local/nginx/sbin/nginx` tồn tại.

Kiểm tra module đã build vào:

```bash
/usr/local/nginx/sbin/nginx -V 2>&1 | tr ' ' '\n' | grep rtmp
# → --add-module=/opt/nginx-rtmp-module
```

### Bước 3b. Tạo service systemd (chạy nền, tự khởi động)

```bash
sudo tee /lib/systemd/system/nginx.service > /dev/null <<'EOF'
[Unit]
Description=nginx - high performance web server
Documentation=http://nginx.org/en/docs/
After=network-online.target remote-fs.target nss-lookup.target
Wants=network-online.target

[Service]
Type=forking
PIDFile=/run/nginx.pid
ExecStartPre=/usr/sbin/nginx -t -c /etc/nginx/nginx.conf
ExecStart=/usr/sbin/nginx -c /etc/nginx/nginx.conf
ExecReload=/bin/kill -s HUP $MAINPID
ExecStop=/bin/kill -s QUIT $MAINPID
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
```

> ⚠️ Nếu cài bằng `make install` (prefix `/usr/local/nginx`), sửa đường dẫn
> trong service thành `/usr/local/nginx/sbin/nginx` và
> `/usr/local/nginx/conf/nginx.conf`.

```bash
sudo systemctl daemon-reload
sudo systemctl enable nginx
sudo systemctl start nginx
sudo systemctl status nginx
```

### Bước 4. Kiểm tra

```bash
curl -I http://localhost
# → HTTP/1.1 200 OK   (hoặc 403/404 cũng chứng tỏ nginx đang chạy)

netstat -tlnp | grep -E ':80|:1935'
```

> ❗ **Lỗi thường gặp** (như hình trong tài liệu): nginx không start vì
> **Apache đang chiếm port 80**. Sửa: `sudo systemctl stop apache2`.

---

## Phần C — VOD qua RTMP

### Bước 1. Lưu video vào server

```bash
sudo mkdir -p /var/media/vod
cd /var/media/vod
# Copy video vào đây, ví dụ:
sudo cp ~/UIT.mp4 /var/media/vod/
ls -lh /var/media/vod/
```

> Tài liệu gốc dùng `/var/vds`; project này dùng `/var/media/vod` cho thống nhất.

### Bước 2. Cấu hình nginx

Mở `/usr/local/nginx/conf/nginx.conf`, thêm **ngoài** block `http {}`:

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

Khởi động lại:

```bash
sudo /usr/local/nginx/sbin/nginx -t          # kiểm tra cú pháp
sudo /usr/local/nginx/sbin/nginx -s reload   # nạp lại
```

### Bước 3. Xem bằng VLC

**VLC → Media → Open Network Stream →**

```
rtmp://<IP_SERVER>:1935/vod/UIT.mp4
```

**Kiểm tra bằng CLI (dùng cho báo cáo):**

```bash
ffprobe -v error -show_streams rtmp://localhost:1935/vod/UIT.mp4
```

Kết quả mong đợi: in ra `codec_name=h264`, `width`, `height`, `duration`.

---

## Phần D — VOD qua HLS

### Bước 1. Cài FFmpeg

```bash
sudo apt install -y ffmpeg
ffmpeg -version | head -1
```

### Bước 2. Convert video sang HLS

```bash
sudo mkdir -p /var/hls/vod
sudo ffmpeg -i /var/media/vod/UIT.mp4 \
    -profile:v baseline -level 3.0 \
    -s 720x400 \
    -start_number 0 \
    -hls_time 10 \
    -hls_list_size 0 \
    -strict -2 \
    -f hls \
    /var/hls/vod/index.m3u8
```

Giải thích tham số:

| Tham số | Ý nghĩa |
|---|---|
| `-i UIT.mp4` | video đầu vào |
| `-profile:v baseline` | profile tương thích rộng (máy yếu, TV cũ) |
| `-level 3.0` | mức H.264 |
| `-s 720x400` | độ phân giải ra |
| `-start_number 0` | segment bắt đầu từ 0 |
| `-hls_time 10` | mỗi segment 10 giây |
| `-hls_list_size 0` | giữ **tất cả** segment trong playlist (VOD) |
| `index.m3u8` | file playlist |

Kiểm tra kết quả:

```bash
ls -lh /var/hls/vod/
cat /var/hls/vod/index.m3u8
```

### Bước 3. Cấu hình nginx (web server)

Trong block `http { server { … } }`:

```nginx
http {
    server {
        listen 80;
        root /var/www/html;

        location /vod {
            alias /var/hls/vod;          # hoặc /tmp/hls nếu theo tài liệu gốc
            types {
                application/vnd.apple.mpegurl m3u8;
                video/mp2t ts;
            }
            add_header Cache-Control no-cache;
            add_header Access-Control-Allow-Origin *;
        }
    }
}
```

```bash
sudo /usr/local/nginx/sbin/nginx -t && sudo /usr/local/nginx/sbin/nginx -s reload
```

### Bước 4. Phát bằng video.js

Tạo `/var/www/html/vod.html`:

```html
<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <title>VOD · video.js</title>
  <link href="https://vjs.zencdn.net/8.10.0/video-js.css" rel="stylesheet">
</head>
<body>
  <video id="my-video" class="video-js vjs-default-skin"
         controls preload="auto" width="800" height="450" data-setup='{}'>
    <source src="/vod/index.m3u8" type="application/x-mpegURL">
    Your browser does not support the video tag.
  </video>
  <script src="https://vjs.zencdn.net/8.10.0/video.min.js"></script>
</body>
</html>
```

Mở `http://<IP_SERVER>/vod.html` → video phát được.

> ✅ Đây chính là chức năng **"Xem VOD qua HLS"**.

---

## Phần E — Live streaming

### Bước 1. Cấu hình nginx thành Live Server

Trong `rtmp { server { … } }`:

```nginx
application live {
    live on;
    # Đẩy luồng sang app hls để sinh HLS
    push rtmp://localhost:1935/hls;
}

application hls {
    live on;
    # Chỉ nhận publish từ localhost (an toàn: người ngoài không đẩy được)
    allow publish 127.0.0.1;
    deny publish all;

    hls on;
    hls_path /var/hls/live;
    hls_fragment 3s;
    hls_nested on;
    hls_fragment_naming system;
}
```

Giải thích:

| Directive | Ý nghĩa |
|---|---|
| `hls_path /var/hls/live` | thư mục chứa playlist + segment (tự tạo nếu chưa có) |
| `hls_fragment 3s` | mỗi segment ~3 giây (thực tế 3s + thời gian decode) |
| `hls_nested on` | mỗi stream 1 thư mục riêng: `/live/<ten>/index.m3u8` |
| `hls_fragment_naming system` | đặt tên segment theo timestamp hệ thống |

```bash
sudo /usr/local/nginx/sbin/nginx -t && sudo /usr/local/nginx/sbin/nginx -s reload
```

Thêm location HTTP để phục vụ HLS:

```nginx
location /live {
    alias /var/hls/live;
    types {
        application/vnd.apple.mpegurl m3u8;
        video/mp2t ts;
    }
    add_header Cache-Control no-cache;
    add_header Access-Control-Allow-Origin *;
}
```

### Bước 2. Phát livestream

**Từ OBS:**

| Trường | Giá trị |
|---|---|
| Service | Custom… |
| Server | `rtmp://<IP_SERVER>:1935/live` |
| Stream Key | `stream` |

**Từ Larix Broadcaster (điện thoại):**

```
URL: rtmp://<IP_SERVER>:1935/live
Stream name: cam1
```

**Từ FFmpeg (giả lập nguồn):**

```bash
ffmpeg -re \
  -f lavfi -i testsrc2=size=1280x720:rate=30 \
  -f lavfi -i sine=frequency=440:sample_rate=44100 \
  -c:v libx264 -preset veryfast -tune zerolatency -g 60 -b:v 2000k \
  -c:a aac -b:a 128k -ar 44100 \
  -f flv rtmp://localhost:1935/live/stream
```

Trong đó `stream` là tên bất kỳ, tương ứng biến `$name` của nginx-rtmp.

### Bước 3. Xem luồng

| Cách | URL |
|---|---|
| HLS trên web | `http://<IP_SERVER>/live/stream/index.m3u8` |
| RTMP (VLC) | `rtmp://<IP_SERVER>:1935/live/stream` |
| Thống kê | `http://<IP_SERVER>/stat` |

**Kiểm chứng bằng CLI:**

```bash
curl -s http://localhost/live/stream/index.m3u8 | head -20
ls -lh /var/hls/live/stream/
```

---

## Phần F — Restream

Thêm vào `application live { … }`:

```nginx
# Đẩy sang YouTube
push rtmp://a.rtmp.youtube.com/live2/<YOUTUBE_STREAM_KEY>;

# Đẩy sang Facebook
push rtmps://live-api-s.facebook.com:443/rtmp/<FACEBOOK_STREAM_KEY>;
```

Nạp lại:

```bash
sudo /usr/local/nginx/sbin/nginx -t && sudo /usr/local/nginx/sbin/nginx -s reload
```

**Cơ chế:** nginx-rtmp nhận luồng từ encoder rồi **push song song** tới mọi
đích khai báo. Mỗi đích là 1 kết nối RTMP độc lập, không ảnh hưởng lẫn nhau.

**Kiểm chứng:**

- Vào **YouTube Studio → Live Control Room** thấy luồng "healthy".
- Hoặc dùng `ffprobe` đọc chính URL đích (nếu nền tảng cho phép).

**Với project này:** API tự sinh file cấu hình và reload nginx:

```bash
curl -X POST http://localhost/api/restream \
  -H "Content-Type: application/json" \
  -d '{"platform":"youtube","url":"rtmp://a.rtmp.youtube.com/live2/abcd-efgh"}'
```

---

## Phần G — Record

Thêm vào `application live { … }`:

```nginx
record all;
record_path /var/media/records;
record_unique on;      # thêm timestamp vào tên file
record_suffix -%d-%m-%Y-%H_%M_%S.flv;
```

Hoặc bật/tắt **lúc chạy** (không cần sửa file):

```bash
# Bắt đầu ghi
curl "http://localhost/control/record/start?app=live&name=stream"

# Dừng ghi
curl "http://localhost/control/record/stop?app=live&name=stream"
```

File ghi ra: `/var/media/records/stream-<timestamp>.flv`
Tải về qua: `http://<IP_SERVER>/records/`

> ⚠️ Cần cấu hình `location /control { rtmp_control all; }` trong block http.

---

## Phần H — Thống kê

Thêm vào block `http { server { … } }`:

```nginx
location /stat {
    rtmp_stat all;
    rtmp_stat_stylesheet stat.xsl;
}

location /control {
    rtmp_control all;
}
```

Copy file XSL từ source module:

```bash
sudo cp /opt/nginx-rtmp-module/stat.xsl /var/www/html/stat.xsl
```

Mở `http://<IP_SERVER>/stat` → bảng HTML realtime:

- **Server**: uptime, băng thông vào/ra, tổng byte.
- **Application**: danh sách app (`live`, `hls`, `vod`, `abr`…).
- **Stream**: tên, thời gian, bitrate, độ phân giải, codec, số client.

Bản XML thuần (để parse): `http://<IP_SERVER>/stat.xml`

---

## Phần I — Adaptive Streaming (ABR)

### Ý tưởng

Tạo **nhiều rendition** (bản chất lượng khác nhau) từ cùng 1 luồng nguồn, rồi
dùng **master playlist** để player tự chọn.

```
master.m3u8
 ├── 1080/index.m3u8   (3000 kbps)
 ├──  720/index.m3u8   (1500 kbps)
 └──  360/index.m3u8   ( 600 kbps)
```

### Cấu hình

```nginx
application abr {
    live on;
    allow publish 127.0.0.1;
    deny publish all;

    exec_push ffmpeg -i rtmp://localhost:1935/abr/$name \
        -vf scale=-2:720 -c:v libx264 -preset veryfast \
        -b:v 1500k -maxrate 1650k -bufsize 3000k \
        -g 60 -keyint_min 60 -sc_threshold 0 \
        -c:a aac -b:a 96k -ar 44100 \
        -f hls -hls_time 2 -hls_list_size 6 \
        -hls_segment_filename /var/hls/abr/720/seg_%05d.ts \
        /var/hls/abr/720/index.m3u8;
    # … tương tự cho 1080 và 360
}
```

**Điểm mấu chốt:** `-g 60 -keyint_min 60 -sc_threshold 0` với 30fps
⇒ **keyframe mỗi 2 giây**, trùng `-hls_time 2` ⇒ mọi rendition có **cùng mốc
segment** ⇒ player chuyển chất lượng không bị giật/nhảy hình.

### Master playlist

```m3u8
#EXTM3U
#EXT-X-VERSION:3
#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=1920x1080
1080/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1500000,RESOLUTION=1280x720
720/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=600000,RESOLUTION=640x360
360/index.m3u8
```

Project này sinh master playlist **động** tại `/api/abr/master.m3u8` — chỉ
liệt kê rendition nào đã có playlist thực tế.

### Kiểm chứng

```bash
# Đếm rendition
curl -s http://localhost/api/abr/master.m3u8 | grep -c STREAM-INF

# Xem từng rendition
curl -sI http://localhost/abr/720/index.m3u8
```

**Demo "theo trạng thái mạng":**
1. Mở `http://localhost/` → tab **📶 Adaptive** → để **🔄 Tự động**.
2. F12 → **Network** → throttle **Slow 3G**.
3. Quan sát player tự tụt xuống 360p, bitrate hiển thị giảm.

---

## Phần J — Chạy bằng Docker (khuyến nghị)

Toàn bộ Phần A–I đã được đóng gói sẵn:

```bash
# 1) Build + chạy
py -3 scripts/manage.py up

# 2) Tạo video mẫu + convert HLS
py -3 scripts/manage.py sample

# 3) Bật nguồn giả lập + mock restream
py -3 scripts/manage.py demo

# 4) Kiểm thử 12 chức năng
py -3 scripts/manage.py test

# 5) Xem trạng thái
py -3 scripts/manage.py status
```

Hoặc dùng Docker Compose thuần:

```bash
docker compose up -d --build
docker compose --profile demo up -d
docker compose ps
docker compose logs -f streaming
docker compose down
```

---

## 📸 Danh sách ảnh cần chụp cho báo cáo

| STT | Ảnh | Cách chụp |
|---:|---|---|
| 1 | `nginx -V` có `--add-module=…rtmp` | terminal |
| 2 | `systemctl status nginx` Active | terminal |
| 3 | VLC phát VOD RTMP | VLC + URL hiển thị |
| 4 | `cat index.m3u8` của VOD | terminal |
| 5 | video.js phát VOD HLS | trình duyệt |
| 6 | OBS đang stream (nút "Stop Streaming" đỏ) | OBS |
| 7 | Web player tab Livestream đang phát | trình duyệt |
| 8 | Larix đang phát từ điện thoại | điện thoại/giả lập |
| 9 | YouTube Studio Live Control Room | trình duyệt |
| 10 | Facebook Live Producer | trình duyệt |
| 11 | Master playlist ABR (3 rendition) | terminal |
| 12 | Player đang ở 360p/720p/1080p | trình duyệt |
| 13 | Throttle Slow 3G + player tụt chất lượng | DevTools |
| 14 | File `.flv` record + `ls -lh` | terminal |
| 15 | `http://IP/stat` bảng thống kê | trình duyệt |
| 16 | `http://IP/api/docs` Swagger | trình duyệt |
| 17 | Kết quả `verify.py` 12/12 | terminal |
