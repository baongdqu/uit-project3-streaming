#!/usr/bin/env bash
# =====================================================================
#  setup_linux.sh — Cài đặt TRỰC TIẾP trên Linux, đúng từng bước của
#  Project3.pdf (mục B.2 → B.3). Dùng khi KHÔNG muốn dùng Docker.
#
#      sudo bash scripts/setup_linux.sh
#
#  Sau khi chạy xong:
#      sudo cp deploy/nginx.service /lib/systemd/system/
#      sudo systemctl daemon-reload && sudo systemctl enable --now nginx
# =====================================================================
set -euo pipefail

NGINX_VER=1.18.0
OPENSSL_VER=1.1.1s
OPT=/opt

log() { printf '\n\033[96m▸ %s\033[0m\n' "$*"; }

if [ "$(id -u)" -ne 0 ]; then
    echo "Hãy chạy bằng sudo." >&2
    exit 1
fi

# ---------- B.2  Môi trường -------------------------------------------
log "Cài gói cơ bản (B.2)"
apt update
apt install -y net-tools git-all build-essential
apt install -y libpcre3 libpcre3-dev libssl-dev zlib1g zlib1g-dev
apt install -y ffmpeg curl ca-certificates

# ---------- B.3  nginx + nginx-rtmp ----------------------------------
log "Tải nginx ${NGINX_VER}, OpenSSL ${OPENSSL_VER}, nginx-rtmp-module (B.3)"
mkdir -p "$OPT"
cd "$OPT"

[ -f "nginx-${NGINX_VER}.tar.gz" ] || \
    wget "https://nginx.org/download/nginx-${NGINX_VER}.tar.gz"
[ -f "openssl-${OPENSSL_VER}.tar.gz" ] || \
    wget "https://www.openssl.org/source/openssl-${OPENSSL_VER}.tar.gz"
[ -d nginx-rtmp-module ] || \
    git clone --depth 1 https://github.com/arut/nginx-rtmp-module.git

tar -xzf "nginx-${NGINX_VER}.tar.gz"
tar -xzf "openssl-${OPENSSL_VER}.tar.gz"

# tắt web server đang chiếm port 80
systemctl stop apache2 2>/dev/null || true
systemctl disable apache2 2>/dev/null || true

# user/group riêng
getent group nginx >/dev/null || groupadd -r nginx
id -u nginx >/dev/null 2>&1 || \
    useradd -r -s /sbin/nologin -d /dev/null -g nginx nginx

log "Configure + make + make install"
cd "${OPT}/nginx-${NGINX_VER}"
./configure \
    --prefix=/usr/local/nginx \
    --sbin-path=/usr/local/nginx/sbin/nginx \
    --conf-path=/usr/local/nginx/conf/nginx.conf \
    --pid-path=/run/nginx.pid \
    --error-log-path=/var/log/nginx/error.log \
    --http-log-path=/var/log/nginx/access.log \
    --user=nginx --group=nginx \
    --with-http_ssl_module \
    --with-http_realip_module \
    --with-http_stub_status_module \
    --with-http_gzip_static_module \
    --with-http_flv_module \
    --with-http_mp4_module \
    --with-threads \
    --add-module="${OPT}/nginx-rtmp-module" \
    --with-openssl="${OPT}/openssl-${OPENSSL_VER}"
make -j"$(nproc)"
make install

# ---------- Dữ liệu + cấu hình của project ---------------------------
log "Tạo thư mục dữ liệu"
mkdir -p /var/www/html /var/media/vod /var/media/records \
         /var/media/clips /var/media/snapshots \
         /var/hls/live /var/hls/vod /var/hls/abr \
         /var/log/nginx /etc/nginx/streaming /run
chown -R nginx:nginx /var/hls /var/media /var/log/nginx || true

log "Cài cấu hình project"
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cp "$REPO_DIR/docker/nginx/nginx.conf" /usr/local/nginx/conf/nginx.conf
cp "$REPO_DIR/docker/nginx/encoder.conf" /usr/local/nginx/conf/encoder.conf
cp "$REPO_DIR/docker/nginx/abr.sh" /usr/local/bin/abr.sh
chmod +x /usr/local/bin/abr.sh
cp -r "$REPO_DIR/docker/nginx/html/." /var/www/html/
[ -f /etc/nginx/streaming/encoder.conf ] || \
    cp "$REPO_DIR/docker/nginx/encoder.conf" /etc/nginx/streaming/encoder.conf
[ -f /etc/nginx/streaming/restream_push.conf ] || \
    echo "# Chưa cấu hình restream" > /etc/nginx/streaming/restream_push.conf

log "Kiểm tra cấu hình"
/usr/local/nginx/sbin/nginx -t

cat <<'EOF'

✅ Xong phần cài đặt nginx + nginx-rtmp.

Bước tiếp theo:
  sudo cp deploy/nginx.service /lib/systemd/system/
  sudo systemctl daemon-reload
  sudo systemctl enable --now nginx
  sudo systemctl status nginx

Sau đó chạy control-api (tuỳ chọn, để có web điều khiển):
  cd docker/control-api && pip3 install -r requirements.txt
  uvicorn app:app --host 127.0.0.1 --port 8090
EOF
