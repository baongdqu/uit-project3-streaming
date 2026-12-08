#!/bin/sh
# =====================================================================
#  entrypoint.sh — chuẩn bị thư mục, sinh master playlist, chạy nginx
#  + watcher theo dõi yêu cầu reload (do control-api tạo ra)
# =====================================================================
set -e

echo "🌐 [streaming] Khởi động nginx + nginx-rtmp…"

# ---- Thư mục dữ liệu -------------------------------------------------
mkdir -p /var/www/html \
         /var/media/vod /var/media/records /var/media/clips /var/media/snapshots \
         /var/hls/live /var/hls/vod /var/hls/abr/360 /var/hls/abr/720 /var/hls/abr/1080 \
         /var/log/nginx /run /etc/nginx/streaming

touch /var/log/nginx/error.log /var/log/nginx/access.log

# File restream rỗng nếu chưa có (include trong nginx.conf)
[ -f /etc/nginx/streaming/restream_push.conf ] || \
  echo "# Chưa cấu hình restream" > /etc/nginx/streaming/restream_push.conf

# Cấu hình mã hoá mặc định nếu chưa có (control-api sẽ ghi đè khi user lưu)
[ -f /etc/nginx/streaming/encoder.conf ] || \
  cp /usr/local/nginx/conf/encoder.conf /etc/nginx/streaming/encoder.conf 2>/dev/null || \
  cat > /etc/nginx/streaming/encoder.conf <<'EOF'
VCODEC=libx264
ACODEC=aac
PRESET=ultrafast
PROFILE=main
TUNE=zerolatency
SEGMENT_TYPE=mpegts
GOP=60
LADDER="1080:3000k:3300k:6000k:128k 720:1500k:1650k:3000k:96k 360:600k:660k:1200k:64k"
EOF

chmod 666 /etc/nginx/streaming/encoder.conf 2>/dev/null || true

# Cấu hình mã hoá mặc định (người dùng sửa được qua web → control-api ghi lại)
if [ ! -f /etc/nginx/streaming/encoder.conf ]; then
  cat > /etc/nginx/streaming/encoder.conf <<'EOF'
VCODEC=libx264
ACODEC=aac
PRESET=ultrafast
PROFILE=main
TUNE=zerolatency
SEGMENT_TYPE=mpegts
GOP=60
LADDER="1080:3000k:3300k:6000k:128k 720:1500k:1650k:3000k:96k 360:600k:660k:1200k:64k"
EOF
  echo "🎛️  [streaming] Tạo encoder.conf mặc định (H.264/AAC, 1080/720/360)"
fi

# ---- Master playlist ABR (fallback tĩnh; API còn sinh bản động) ------
cat > /var/hls/abr/master.m3u8 <<'EOF'
#EXTM3U
#EXT-X-VERSION:3
#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=1920x1080
/abr/1080/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1500000,RESOLUTION=1280x720
/abr/720/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=600000,RESOLUTION=640x360
/abr/360/index.m3u8
EOF

chown -R nginx:nginx /var/hls /var/media /var/log/nginx /run 2>/dev/null || true
chmod -R 777 /var/hls /var/media /etc/nginx/streaming 2>/dev/null || true

# ---- Kiểm tra cấu hình ----------------------------------------------
echo "🔧 Kiểm tra cấu hình nginx…"
/usr/local/nginx/sbin/nginx -t

# ---- Watcher: reload khi control-api yêu cầu -------------------------
#  control-api ghi file trigger (mtime thay đổi) sau khi cập nhật
#  restream_push.conf. Watcher kiểm tra cú pháp rồi reload, và ghi kết
#  quả vào reload.status để API biết thành công hay không.
RELOAD_TRIGGER=/etc/nginx/streaming/reload.trigger
RELOAD_STATUS=/etc/nginx/streaming/reload.status
touch "$RELOAD_TRIGGER"
echo "idle" > "$RELOAD_STATUS"

(
  last=$(stat -c %Y "$RELOAD_TRIGGER" 2>/dev/null || echo 0)
  while true; do
    sleep 1
    now=$(stat -c %Y "$RELOAD_TRIGGER" 2>/dev/null || echo 0)
    if [ "$now" != "$last" ]; then
      last="$now"
      if /usr/local/nginx/sbin/nginx -t >/dev/null 2>&1; then
        if /usr/local/nginx/sbin/nginx -s reload >/dev/null 2>&1; then
          echo "ok" > "$RELOAD_STATUS"
          echo "🔁 [streaming] Đã reload cấu hình (restream)"
        else
          echo "reload_failed" > "$RELOAD_STATUS"
        fi
      else
        # hoàn tác: xoá toàn bộ push nếu cấu hình hỏng
        echo "# rollback: cấu hình không hợp lệ" > /etc/nginx/streaming/restream_push.conf
        if /usr/local/nginx/sbin/nginx -t >/dev/null 2>&1; then
          /usr/local/nginx/sbin/nginx -s reload >/dev/null 2>&1
        fi
        echo "invalid" > "$RELOAD_STATUS"
        echo "⚠️  [streaming] Cấu hình restream không hợp lệ — đã rollback"
      fi
    fi
  done
) &

echo "✅ Cấu hình hợp lệ — chạy nginx"
exec /usr/local/nginx/sbin/nginx -g "daemon off;"
