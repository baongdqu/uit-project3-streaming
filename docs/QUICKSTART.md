# ⚡ QUICKSTART — 5 phút để chạy hệ thống

> Dành cho người chấm bài / demo nhanh.

---

## 1️⃣ Yêu cầu

- **Docker Desktop** đang chạy
- **Python 3.9+** (để chạy script tiện ích)
- **FFmpeg** trong PATH (để phát thử từ máy host)

Kiểm tra:

```bash
docker version
py -3 --version
ffmpeg -version | head -1
```

---

## 2️⃣ Chạy (1 lệnh)

```bash
py -3 scripts/manage.py up
```

Lệnh này build và khởi động:
- `streaming-server` — nginx 1.18 + nginx-rtmp (port 80, 1935)
- `streaming-control-api` — FastAPI (port nội bộ 8090, proxy qua `/api`)

Chờ ~15s cho healthy:

```bash
docker compose ps
```

Kỳ vọng: cả 2 dòng đều `(healthy)`.

---

## 3️⃣ Mở web player

👉 <http://localhost/>

| Tab | Xem gì |
|---|---|
| 📡 Livestream | phát HLS thời gian thực |
| 🎞️ VOD | phát video on-demand |
| 📶 Adaptive | chọn 360p / 720p / 1080p |
| 📊 Thống kê | bitrate, codec, client realtime |
| ⚙️ Điều khiển | record, restream, self-test |
| 📚 Hướng dẫn | lệnh cài đặt gốc |

---

## 4️⃣ Tạo nội dung để phát

### VOD mẫu (30 giây)

```bash
py -3 scripts/manage.py sample
```

→ tab **VOD** sẽ có `sample.mp4` xem qua HLS.
→ VLC mở `rtmp://localhost:1935/vod/sample.mp4` để xem qua RTMP.

### Livestream

**Cách A — ffmpeg (nhanh nhất):**

```bash
py -3 scripts/demo_source.py testsrc
```

**Cách B — webcam thật:**

```bash
py -3 scripts/demo_source.py camera
```

**Cách C — OBS:**

| Trường | Giá trị |
|---|---|
| Server | `rtmp://localhost:1935/live` |
| Stream Key | `stream` |

**Cách D — điện thoại (Larix Broadcaster):**

```
rtmp://<IP-máy-tính>:1935/live/cam1
```

---

## 5️⃣ Kiểm chứng 12 chức năng

```bash
py -3 scripts/manage.py demo     # bật nguồn giả lập + mock restream
py -3 scripts/verify.py
```

Kỳ vọng: **13/13 kiểm tra đạt** (bao gồm kiểm tra hạ tầng).

Chi tiết bằng chứng: [`docs/MINH_CHUNG.md`](MINH_CHUNG.md)

---

## 6️⃣ Restream thử (không cần stream key thật)

```bash
# với profile demo đang chạy
curl -X POST http://localhost/api/restream \
  -H "Content-Type: application/json" \
  -d '{"platform":"youtube","url":"rtmp://mock-ingest:1935/live/yt-demo"}'

# kiểm tra "nền tảng" đã nhận luồng
curl -s http://localhost:8081/stat.xml | grep -A3 "yt-demo"
```

Kỳ vọng: thấy `<publishing/>` và `bw_video` > 0.

👉 Với YouTube/Facebook thật: thay URL bằng
`rtmp://a.rtmp.youtube.com/live2/<KEY>` hoặc
`rtmps://live-api-s.facebook.com:443/rtmp/<KEY>`.

---

## 7️⃣ Dừng

```bash
py -3 scripts/manage.py down       # giữ dữ liệu
py -3 scripts/manage.py clean      # xoá cả volume + image
```

---

## 🆘 Gặp lỗi?

| Lỗi | Xử lý |
|---|---|
| Port 80/1935 bận | Sửa `ports:` trong `docker-compose.yml` (vd `8080:80`) |
| Port 8081/1936 bận | Đổi port của service `mock-ingest` |
| `docker compose ps` không healthy | `docker compose logs streaming` |
| Player trống | Chưa có luồng → chạy `py -3 scripts/demo_source.py testsrc` |
| Không có âm thanh | Nguồn ffmpeg cần thêm `-f lavfi -i sine=…` (script đã có sẵn) |
| ABR chậm xuất hiện | Transcode mất ~10–20s cho segment đầu tiên |

Xem đầy đủ: [`README.md`](../README.md#-xử-lý-sự-cố)
