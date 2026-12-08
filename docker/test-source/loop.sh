#!/bin/sh
# =====================================================================
#  Nguồn livestream giả lập: đồng hồ + tone 440Hz, đẩy liên tục vào RTMP.
#  Dùng để demo khi không có OBS/camera.
# =====================================================================
RTMP_URL="${RTMP_URL:-rtmp://streaming:1935/live/stream}"
VIDEO_SIZE="${VIDEO_SIZE:-1280x720}"
FPS="${FPS:-30}"

echo "🎥 test-source → $RTMP_URL ($VIDEO_SIZE @ ${FPS}fps)"

while true; do
  ffmpeg -hide_banner -loglevel warning -nostdin -re \
    -f lavfi -i "testsrc2=size=${VIDEO_SIZE}:rate=${FPS}" \
    -f lavfi -i "sine=frequency=440:sample_rate=44100" \
    -c:v libx264 -preset ultrafast -tune zerolatency \
    -profile:v main -pix_fmt yuv420p -g 60 -keyint_min 60 -b:v 1500k \
    -c:a aac -b:a 128k -ar 44100 \
    -f flv "$RTMP_URL"
  echo "⚠️ ffmpeg thoát, thử lại sau 3s…"
  sleep 3
done
