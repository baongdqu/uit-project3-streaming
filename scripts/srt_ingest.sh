#!/bin/sh
# =====================================================================
#  srt_ingest.sh — Cầu nối SRT → RTMP (tuỳ chọn)
#
#  Đề bài nêu Live streaming "với các giao thức: RTMP, HLS, SRT, …".
#  nginx-rtmp KHÔNG nói SRT trực tiếp, nên dùng FFmpeg làm gateway:
#  nhận SRT ở cổng 9000 rồi publish vào app `live` như mọi encoder khác.
#
#  Cách dùng (trên máy host):
#      sh scripts/srt_ingest.sh                 # lắng nghe SRT :9000
#      STREAM=mycam sh scripts/srt_ingest.sh    # đổi tên luồng
#
#  Phía gửi (OBS có plugin SRT, hoặc ffmpeg):
#      ffmpeg -re -i input.mp4 -c copy -f mpegts \
#        "srt://<IP_SERVER>:9000?mode=caller"
#
#  Sau đó xem như luồng RTMP bình thường:
#      http://<IP>/live/${STREAM}/index.m3u8
# =====================================================================
set -e

STREAM="${STREAM:-srt_in}"
SRT_PORT="${SRT_PORT:-9000}"
TARGET="rtmp://127.0.0.1:1935/live/${STREAM}"

echo "🎧 SRT gateway: srt://0.0.0.0:${SRT_PORT}  →  ${TARGET}"
echo "   (Ctrl+C để dừng)"

# chạy bên trong container để dùng chung mạng với nginx-rtmp
exec docker exec -i streaming-server ffmpeg \
    -hide_banner -loglevel warning -nostdin \
    -fflags nobuffer -flags low_delay \
    -i "srt://0.0.0.0:${SRT_PORT}?mode=listener&latency=200&transtype=live" \
    -c copy -f flv "$TARGET"
