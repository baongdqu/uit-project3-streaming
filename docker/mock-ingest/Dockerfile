# =====================================================================
#  mock-ingest — "YouTube/Facebook" giả lập (không cần stream key thật)
#  Dùng lại image nginx-rtmp của project, chỉ thay cấu hình.
# =====================================================================
FROM uit/streaming-nginx:1.0

COPY nginx.conf /usr/local/nginx/conf/nginx.conf
COPY entrypoint.sh /usr/local/bin/mock-entrypoint.sh
RUN chmod +x /usr/local/bin/mock-entrypoint.sh

EXPOSE 1935 8080

HEALTHCHECK --interval=20s --timeout=5s --start-period=8s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8080/healthz || exit 1

ENTRYPOINT ["/usr/local/bin/mock-entrypoint.sh"]
