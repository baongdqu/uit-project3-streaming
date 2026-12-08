# =====================================================================
#  Nginx + nginx-rtmp-module  (build from source, đúng theo tài liệu lab)
#    nginx 1.18.0 · OpenSSL 1.1.1s · nginx-rtmp-module (arut)
# =====================================================================
FROM debian:12-slim AS builder

ARG NGINX_VERSION=1.18.0
ARG OPENSSL_VERSION=1.1.1s

ENV DEBIAN_FRONTEND=noninteractive

# Thư viện phụ thuộc cần cho việc build (bước "Cài đặt môi trường")
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
        git \
        wget \
        libpcre3 libpcre3-dev \
        zlib1g zlib1g-dev \
        libssl-dev \
        perl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt

# Bước 1. Tải nginx + openssl + nginx-rtmp-module
RUN wget -q https://nginx.org/download/nginx-${NGINX_VERSION}.tar.gz \
 && wget -q https://www.openssl.org/source/openssl-${OPENSSL_VERSION}.tar.gz \
 && git clone --depth 1 https://github.com/arut/nginx-rtmp-module.git \
 && tar -xzf nginx-${NGINX_VERSION}.tar.gz \
 && tar -xzf openssl-${OPENSSL_VERSION}.tar.gz

WORKDIR /opt/nginx-${NGINX_VERSION}

# Bước 3. Cấu hình + biên dịch + cài đặt
RUN ./configure \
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
        --with-http_secure_link_module \
        --with-http_flv_module \
        --with-http_mp4_module \
        --with-http_auth_request_module \
        --with-threads \
        --with-file-aio \
        --add-module=/opt/nginx-rtmp-module \
        --with-openssl=/opt/openssl-${OPENSSL_VERSION} \
        --with-openssl-opt="no-shared no-tests" \
 && make -j"$(nproc)" \
 && make install

# =====================================================================
#  Runtime image
# =====================================================================
FROM debian:12-slim

ENV DEBIAN_FRONTEND=noninteractive

# ffmpeg: cần cho transcode ABR (exec_push), snapshot, clip
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpcre3 \
        zlib1g \
        libssl3 \
        ca-certificates \
        tzdata \
        curl \
        procps \
        ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Tạo user/group riêng cho nginx (giống lab)
RUN groupadd -r nginx && useradd -r -s /sbin/nologin -d /dev/null -g nginx nginx

COPY --from=builder /usr/local/nginx /usr/local/nginx
COPY --from=builder /opt/nginx-rtmp-module/stat.xsl /usr/local/nginx/html/stat.xsl

WORKDIR /usr/local/nginx

# Cấu hình mặc định của project
COPY nginx.conf /usr/local/nginx/conf/nginx.conf
COPY encoder.conf /usr/local/nginx/conf/encoder.conf
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
COPY abr.sh /usr/local/bin/abr.sh
RUN chmod +x /usr/local/bin/entrypoint.sh /usr/local/bin/abr.sh

RUN mkdir -p /var/www/html /var/media/vod /var/media/records /var/media/clips \
             /var/media/snapshots /var/hls/live /var/hls/vod /var/hls/abr/360 \
             /var/hls/abr/720 /var/hls/abr/1080 /var/log/nginx /run \
             /etc/nginx/streaming \
 && chown -R nginx:nginx /var/hls /var/media /var/log/nginx /run /etc/nginx/streaming

EXPOSE 80 1935
STOPSIGNAL SIGQUIT

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://127.0.0.1/healthz || exit 1

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
