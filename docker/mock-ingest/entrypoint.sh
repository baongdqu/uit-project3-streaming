#!/bin/sh
# =====================================================================
#  entrypoint mock-ingest — chỉ chạy nginx với cấu hình nhận RTMP
# =====================================================================
set -e
mkdir -p /var/log/nginx /run
touch /var/log/nginx/mock-error.log /var/log/nginx/mock-access.log
echo "🛰️  [mock-ingest] Sẵn sàng nhận restream tại rtmp://<host>:1935/live/<ten>"
echo "    Thống kê: http://<host>:8080/stat.xml"
exec /usr/local/nginx/sbin/nginx -g "daemon off;"
