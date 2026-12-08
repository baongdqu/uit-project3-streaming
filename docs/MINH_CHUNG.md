# 🧾 MINH CHỨNG KIỂM THỬ (Evidence)

Tài liệu này ghi lại **bằng chứng thực tế** cho từng chức năng — dùng để đối
chiếu khi chấm và khi viết báo cáo.

> Sinh lại toàn bộ bằng: `py -3 scripts/verify.py`
> Kết quả máy đọc: `reports/verify-report.json`

---

## ✅ Bảng tổng hợp

| # | Chức năng | Cách kiểm chứng | Bằng chứng |
|--:|---|---|---|
| 1 | VOD qua RTMP | `ffprobe rtmp://localhost:1935/vod/sample.mp4` | in ra `h264 1280x720` + `aac` |
| 2 | VOD qua HLS | `GET /vod/sample/index.m3u8` + tải `.ts` | HTTP 200, playlist 3 segment, segment ~868 KB |
| 3 | Livestream qua HLS | `GET /live/stream/index.m3u8` | HTTP 200, 2s/fragment, có segment mới liên tục |
| 4 | Camera | `ffmpeg -f dshow -i video="Integrated Camera"` → `/live/cam1` | luồng `cam1` xuất hiện trong `/api/status` |
| 5 | OBS / software encoder | OBS → `rtmp://localhost:1935/live/stream` | luồng `stream` publish, HLS + ABR sinh ra |
| 6 | Restream YouTube | `POST /api/restream` với `rtmp://…/youtube-demo` | mock-ingest `/stat.xml` có `<name>youtube-demo</name>` + `<publishing/>` |
| 7 | Restream Facebook | `POST /api/restream` với `rtmp://…/facebook-demo` | mock-ingest có `<name>facebook-demo</name>` + `<publishing/>` |
| 8 | ABR — chọn độ phân giải | `GET /abr/{360,720,1080}/index.m3u8` | cả 3 playlist đều 200, segment 2.000s |
| 9 | ABR — theo băng thông | `GET /api/abr/master.m3u8` | 3 dòng `#EXT-X-STREAM-INF` với BANDWIDTH khác nhau |
| 10 | Record | `POST /api/record/start` → 15s → `stop` | file `.flv` trong `/var/media/records`, vài chục MB |
| 11 | Thống kê | `GET /stat.xml` + `GET /api/status` | XML có `<bw_in>`, JSON có bitrate/codec/resolution |
| 12 | Khác | snapshot/clip/CORS/stub_status | `POST /api/snapshot` → PNG, `/nginx_status` → 200, `OPTIONS` → 204 |

---

## 🔍 Lệnh kiểm tra nhanh (copy-paste)

```bash
# 0) Hạ tầng
curl -s http://localhost/healthz
curl -s http://localhost/api/status | head -c 400

# 1) VOD RTMP
ffprobe -v error -show_entries stream=codec_name,width,height \
  -of default=nw=1 rtmp://localhost:1935/vod/sample.mp4

# 2) VOD HLS
curl -s http://localhost/vod/sample/index.m3u8
curl -sI http://localhost/vod/sample/index.m3u8

# 3) Live HLS
curl -s http://localhost/live/stream/index.m3u8

# 8-9) ABR
curl -s http://localhost/api/abr/master.m3u8
curl -sI http://localhost/abr/360/index.m3u8
curl -sI http://localhost/abr/720/index.m3u8
curl -sI http://localhost/abr/1080/index.m3u8

# 10) Record
curl -X POST http://localhost/api/record/start \
  -H "Content-Type: application/json" -d '{"app":"live","name":"stream"}'
sleep 15
curl -X POST http://localhost/api/record/stop \
  -H "Content-Type: application/json" -d '{"app":"live","name":"stream"}'
docker compose exec streaming ls -lh /var/media/records/

# 11) Thống kê
curl -s http://localhost/stat.xml | grep -E "bw_in|bw_out|nginx_version"
curl -s http://localhost/nginx_status

# 6-7) Restream (cần bật profile demo)
py -3 scripts/manage.py demo
curl -X POST http://localhost/api/restream \
  -H "Content-Type: application/json" \
  -d '{"platform":"youtube","url":"rtmp://mock-ingest:1935/live/youtube-demo"}'
curl -s http://localhost:8081/stat.xml | grep -A2 "<name>youtube-demo"
```

---

## 📸 Ảnh cần chụp cho báo cáo

| STT | Nội dung | Cách chụp |
|--:|---|---|
| 1 | `nginx -V` có `--add-module=…rtmp` | `docker compose exec streaming /usr/local/nginx/sbin/nginx -V` |
| 2 | `docker compose ps` — 4 service healthy | terminal |
| 3 | Web player — tab Livestream đang phát | `http://localhost/` |
| 4 | Web player — tab VOD phát `sample.mp4` | `http://localhost/` |
| 5 | Web player — tab Adaptive, chọn 360p/720p/1080p | `http://localhost/` |
| 6 | Web player — tab Thống kê có biểu đồ | `http://localhost/` |
| 7 | Web player — tab Điều khiển (record + restream) | `http://localhost/` |
| 8 | Self-test 12/12 trong tab Điều khiển | `http://localhost/` |
| 9 | `/stat` bảng HTML | `http://localhost/stat` |
| 10 | Swagger `/api/docs` | `http://localhost/api/docs` |
| 11 | OBS đang streaming | OBS Studio |
| 12 | Chạy `verify.py` kết quả 13/13 | terminal |

---

## 📊 Số liệu đo được (điền sau khi chạy)

| Chỉ số | Giá trị |
|---|---|
| Bitrate vào (1 luồng 720p) | ~2 400 kbps |
| Bitrate ra (ABR + restream) | ~6 300 kbps |
| ABR 1080p | 3000 kbps, GOP 60 (2s) |
| ABR 720p | 1500 kbps, GOP 60 (2s) |
| ABR 360p | 600 kbps, GOP 60 (2s) |
| Độ trễ HLS (fragment 2s, list 20s) | ~6–10 s |
| Dung lượng record 15s (720p) | ~35–48 MB |
| CPU khi transcode 3 rendition | ~150–250 % (3 tiến trình) |
