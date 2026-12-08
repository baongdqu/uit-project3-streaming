#!/usr/bin/env python3
"""
test_config.py — Kiểm tra tĩnh cấu hình nginx & tính nhất quán của project.

Chạy được mà KHÔNG cần Docker (kiểm tra offline):
    py -3 scripts/test_config.py

Kiểm tra:
  • nginx.conf: cân bằng dấu ngoặc, các directive bắt buộc, tham chiếu file
  • docker-compose.yml: YAML hợp lệ, service/port/volume
  • HTML/JS/CSS: file tồn tại, không có tham chiếu gãy
  • Python: import & cú pháp
  • Tài liệu: các file bắt buộc
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NGINX = ROOT / "docker" / "nginx"

GREEN, RED, YELLOW, CYAN, DIM, RESET = (
    "\033[92m", "\033[91m", "\033[93m", "\033[96m", "\033[2m", "\033[0m"
)

class Checker:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0
        self.failures: list[str] = []

    def check(self, name: str, cond: bool, detail: str = "") -> bool:
        if cond:
            self.passed += 1
            print(f"  {GREEN}✅{RESET} {name}" + (f"  {DIM}{detail}{RESET}" if detail else ""))
        else:
            self.failed += 1
            self.failures.append(name)
            print(f"  {RED}❌{RESET} {name}" + (f"  {DIM}{detail}{RESET}" if detail else ""))
        return cond

    def section(self, title: str) -> None:
        print(f"\n{CYAN}▸ {title}{RESET}")


def test_nginx_conf(c: Checker) -> None:
    c.section("nginx.conf")
    p = NGINX / "nginx.conf"
    if not c.check("File tồn tại", p.exists(), str(p)):
        return
    text = p.read_text(encoding="utf-8")

    # cân bằng ngoặc
    depth = 0
    bad_line = 0
    for i, line in enumerate(text.split("\n"), 1):
        stripped = line.split("#")[0]
        depth += stripped.count("{") - stripped.count("}")
        if depth < 0:
            bad_line = i
            break
    c.check("Dấu ngoặc nhọn cân bằng", depth == 0 and bad_line == 0,
            f"depth cuối = {depth}, sai ở dòng {bad_line}" if (depth or bad_line) else "")

    # directive bắt buộc
    required = [
        ("rtmp {", "block rtmp"),
        ("listen 1935", "RTMP listen"),
        ("application vod", "app VOD"),
        ("play /var/media/vod", "play VOD"),
        ("application live", "app live"),
        ("application hls", "app HLS"),
        ("hls on", "hls on"),
        ("hls_path /var/hls/live", "hls_path live"),
        ("hls_nested on", "hls nested"),
        ("hls_fragment 2s", "hls fragment"),
        ("exec_push /usr/local/bin/abr.sh", "transcode ABR (abr.sh)"),
        ("location /stat", "thống kê /stat"),
        ("rtmp_stat all", "rtmp_stat"),
        ("location /control", "control module"),
        ("rtmp_control all", "rtmp_control"),
        ("location /live/", "serve HLS live"),
        ("location /abr/", "serve HLS ABR"),
        ("location /vod/", "serve HLS VOD"),
        ("location /api/", "proxy API"),
        ("allow publish 127.0.0.1", "bảo mật publish"),
        ("restream_push.conf", "include restream"),
        ("application/vnd.apple.mpegurl m3u8", "MIME m3u8"),
        ("video/mp2t", "MIME ts"),
        ("Cache-Control", "cache HLS"),
        ("Access-Control-Allow-Origin", "CORS"),
    ]
    for needle, label in required:
        c.check(f"có {label}", needle in text, f"«{needle}»")

    # 3 rendition qua abr.sh (slot 1..4, đọc encoder.conf)
    for slot in ("1", "2", "3"):
        c.check(f"gọi abr.sh slot {slot}", f"abr.sh {slot};" in text)

    # encoder.conf phải tồn tại và có đủ khoá cấu hình
    enc = NGINX / "encoder.conf"
    if c.check("encoder.conf tồn tại", enc.exists(), str(enc)):
        t = enc.read_text(encoding="utf-8")
        for needle, label in [
            ("VCODEC=", "khoá VCODEC (chuẩn nén video)"),
            ("ACODEC=", "khoá ACODEC (chuẩn nén audio)"),
            ("PRESET=", "khoá PRESET"),
            ("SEGMENT_TYPE=", "khoá SEGMENT_TYPE (TS/fMP4)"),
            ("LADDER=", "khoá LADDER (thang độ phân giải)"),
            ("GOP=", "khoá GOP"),
        ]:
            c.check(f"encoder.conf có {label}", needle in t)

    # abr.sh phải đọc cấu hình runtime thay vì hardcode
    abr = NGINX / "abr.sh"
    if c.check("abr.sh tồn tại", abr.exists(), str(abr)):
        t = abr.read_text(encoding="utf-8")
        for needle, label in [
            ("encoder.conf", "đọc encoder.conf"),
            ("LADDER", "duyệt LADDER theo slot"),
            ("VCODEC", "dùng VCODEC cấu hình"),
            ("ACODEC", "dùng ACODEC cấu hình"),
            ("-keyint_min", "GOP căn mốc (keyint_min)"),
            ("-sc_threshold 0", "tắt scene-cut (GOP cố định)"),
            ("GOP", "biến GOP cấu hình được"),
            ("-hls_time 2", "hls_time 2s"),
            ("libx265", "hỗ trợ H.265"),
            ("fmp4", "hỗ trợ fMP4"),
            ("mkdir -p", "tự tạo thư mục"),
        ]:
            c.check(f"abr.sh có {label}", needle in t, f"«{needle}»")

    # worker_processes 1 để tránh race ghi .bak của nginx-rtmp
    c.check("worker_processes 1 (tránh race HLS .bak)",
            re.search(r"^worker_processes\s+1;", text, re.M) is not None)

    # không còn upstream chết
    c.check("không dùng upstream tĩnh (dùng resolver Docker)",
            "upstream control_api" not in text)

    # alias khớp path
    alias_map = [
        (r"location /live/", r"alias /var/hls/live/"),
        (r"location /abr/", r"alias /var/hls/abr/"),
        (r"location /vod/", r"alias /var/hls/vod/"),
    ]
    for loc, al in alias_map:
        i = text.find(loc)
        ok = i > 0 and al in text[i:i + 400]
        c.check(f"{loc} → {al}", ok)


def test_docker(c: Checker) -> None:
    c.section("Docker")
    df = NGINX / "Dockerfile"
    c.check("Dockerfile nginx tồn tại", df.exists())
    if df.exists():
        t = df.read_text(encoding="utf-8")
        c.check("build nginx 1.18.0", "NGINX_VERSION=1.18.0" in t)
        c.check("OpenSSL 1.1.1s", "OPENSSL_VERSION=1.1.1s" in t)
        c.check("add-module rtmp", "--add-module=/opt/nginx-rtmp-module" in t)
        c.check("cài ffmpeg runtime", "ffmpeg" in t)
        c.check("tạo user/group nginx", "groupadd -r nginx" in t and "useradd -r" in t)
        c.check("copy stat.xsl", "stat.xsl" in t)
        c.check("EXPOSE 80 1935", "EXPOSE 80 1935" in t)
        c.check("healthcheck", "HEALTHCHECK" in t)

    ep = NGINX / "entrypoint.sh"
    c.check("entrypoint.sh tồn tại", ep.exists())
    if ep.exists():
        t = ep.read_text(encoding="utf-8")
        c.check("entrypoint chạy nginx daemon off", "daemon off" in t)
        c.check("entrypoint tạo master playlist", "master.m3u8" in t)
        c.check("entrypoint có nginx -t", "nginx -t" in t)

    compose = ROOT / "docker-compose.yml"
    c.check("docker-compose.yml tồn tại", compose.exists())
    if compose.exists():
        t = compose.read_text(encoding="utf-8")
        for needle, label in [
            ("1935:1935", "map port RTMP"),
            ("80:80", "map port HTTP"),
            ("streaming:", "service streaming"),
            ("control-api:", "service control-api"),
            ("mock-ingest:", "service mock-ingest"),
            ("test-source:", "service test-source"),
            ("condition: service_healthy", "depends_on healthy"),
            ("volumes:", "volumes"),
            ("networks:", "networks"),
        ]:
            c.check(f"compose có {label}", needle in t)
        # YAML parse
        try:
            import yaml
            data = yaml.safe_load(t)
            c.check("YAML hợp lệ", isinstance(data, dict) and "services" in data)
            svcs = data.get("services", {})
            c.check("có ≥ 4 service", len(svcs) >= 4, f"{len(svcs)} service")
            for s in ("streaming", "control-api"):
                c.check(f"{s} có healthcheck", "healthcheck" in svcs.get(s, {}))
        except ImportError:
            print(f"  {YELLOW}⚠️  bỏ qua parse YAML (thiếu PyYAML){RESET}")
        except Exception as exc:
            c.check("YAML hợp lệ", False, str(exc))

    api_df = ROOT / "docker" / "control-api" / "Dockerfile"
    c.check("Dockerfile control-api tồn tại", api_df.exists())
    req = ROOT / "docker" / "control-api" / "requirements.txt"
    c.check("requirements.txt tồn tại", req.exists())
    if req.exists():
        t = req.read_text(encoding="utf-8")
        for pkg in ("fastapi", "uvicorn", "httpx", "pydantic"):
            c.check(f"có {pkg}", pkg in t)


def test_web(c: Checker) -> None:
    c.section("Web player")
    html = NGINX / "html"
    for f in ("index.html", "app.js", "style.css", "poster-live.svg",
              "poster-vod.svg", "vod-videojs.html", "qr.html",
              "manifest.webmanifest", "sw.js",
              "icons/icon-192.png", "icons/icon-512.png",
              "vendor/video.min.js", "vendor/video-js.min.css",
              "vendor/qrcode.min.js"):
        c.check(f"tồn tại {f}", (html / f).exists())

    # PWA
    man = html / "manifest.webmanifest"
    if man.exists():
        t = man.read_text(encoding="utf-8")
        for needle, label in [
            ('"display": "standalone"', "chế độ standalone"),
            ('icon-192.png', "icon 192"),
            ('icon-512.png', "icon 512"),
            ('"maskable"', "icon maskable"),
            ('"start_url"', "start_url"),
            ('"shortcuts"', "shortcut Live/VOD"),
        ]:
            c.check(f"manifest có {label}", needle in t, f"«{needle}»")

    sw = html / "sw.js"
    if sw.exists():
        t = sw.read_text(encoding="utf-8")
        c.check("sw.js cache vỏ app", "SHELL" in t)
        c.check("sw.js KHÔNG cache HLS", "m3u8" in t and "isLiveData" in t)
        c.check("sw.js skipWaiting", "skipWaiting" in t)

    idx0 = html / "index.html"
    if idx0.exists():
        t = idx0.read_text(encoding="utf-8")
        c.check("index.html có manifest", "manifest.webmanifest" in t)
        c.check("index.html đăng ký SW", "serviceWorker.register" in t)
        c.check("index.html có nút cài app", "btn-install" in t)
        c.check("index.html có theme-color", "theme-color" in t)

    # Video.js — đề bài yêu cầu ở mục 4.2 Bước 4
    vjs = html / "vod-videojs.html"
    if vjs.exists():
        t = vjs.read_text(encoding="utf-8")
        for needle, label in [
            ("video.min.js", "nạp video.js"),
            ("video-js.min.css", "nạp CSS video.js"),
            ('class="video-js', "dùng class video-js"),
            ("data-setup", "data-setup như mẫu"),
            ('id="my-video"', "id my-video như mẫu"),
            ("application/x-mpegURL", "source type x-mpegURL"),
            ("qualityLevels", "chọn chất lượng qua VHS"),
        ]:
            c.check(f"Video.js có {label}", needle in t)
        c.check("video.js asset > 300KB",
                (html / "vendor" / "video.min.js").stat().st_size > 300_000
                if (html / "vendor" / "video.min.js").exists() else False)

    idx = html / "index.html"
    if idx.exists():
        t = idx.read_text(encoding="utf-8")
        for needle, label in [
            ("hls.js", "nạp hls.js"),
            ("/app.js", "nạp app.js"),
            ("/style.css", "nạp style.css"),
            ('id="live-video"', "player live"),
            ('id="vod-video"', "player VOD"),
            ('id="abr-video"', "player ABR"),
            ('id="panel-live"', "tab live"),
            ('id="panel-vod"', "tab vod"),
            ('id="panel-abr"', "tab ABR"),
            ('id="panel-stats"', "tab thống kê"),
            ('id="panel-control"', "tab điều khiển"),
            ('id="panel-guide"', "tab hướng dẫn"),
            ('id="btn-selftest"', "nút self-test"),
            ("/stat", "link /stat"),
            ("/api/docs", "link Swagger"),
        ]:
            c.check(f"index.html có {label}", needle in t)

    js = html / "app.js"
    if js.exists():
        t = js.read_text(encoding="utf-8")
        for needle, label in [
            ("/status", "gọi /status"),
            ("/vod", "gọi /vod"),
            ("/restream", "gọi /restream"),
            ("/record/start", "gọi record start"),
            ("/record/stop", "gọi record stop"),
            ("/vod/convert", "gọi convert"),
            ("/encoder", "gọi cấu hình encoder"),
            ("enc-vcodec", "chọn chuẩn nén video"),
            ("enc-acodec", "chọn chuẩn nén audio"),
            ("enc-ladder", "sửa thang độ phân giải"),
            ("VCODEC_LABEL", "nhãn codec thân thiện"),
            ("master.m3u8", "dùng master playlist"),
            ("currentLevel", "điều khiển level ABR"),
            ("autoLevelEnabled", "phát hiện ABR tự động"),
            ("CHECKS", "danh sách self-test"),
        ]:
            c.check(f"app.js có {label}", needle in t)
        c.check("app.js có fallback HLS gốc (Safari)",
                "canPlayType('application/vnd.apple.mpegurl')" in t)
        c.check("app.js có xử lý lỗi fatal", "data.fatal" in t)

    css = html / "style.css"
    if css.exists():
        t = css.read_text(encoding="utf-8")
        c.check("style.css có grid layout", "grid" in t)
        c.check("style.css responsive", "@media" in t)


def test_python(c: Checker) -> None:
    c.section("Python")
    import py_compile
    files = [
        ROOT / "scripts" / "verify.py",
        ROOT / "scripts" / "manage.py",
        ROOT / "scripts" / "demo_source.py",
        ROOT / "scripts" / "build_report.py",
        ROOT / "docker" / "control-api" / "app.py",
    ]
    for f in files:
        ok = f.exists()
        if ok:
            try:
                py_compile.compile(str(f), doraise=True)
            except py_compile.PyCompileError as exc:
                ok = False
                detail = str(exc)[:120]
            else:
                detail = ""
        else:
            detail = "không tồn tại"
        c.check(f"compile {f.name}", ok, detail)

    app = ROOT / "docker" / "control-api" / "app.py"
    if app.exists():
        t = app.read_text(encoding="utf-8")
        for ep, label in [
            ('@app.get("/health")', "GET /health"),
            ('@app.get("/status")', "GET /status"),
            ('@app.get("/streams")', "GET /streams"),
            ('@app.get("/vod")', "GET /vod"),
            ('@app.post("/record/start")', "POST record/start"),
            ('@app.post("/record/stop")', "POST record/stop"),
            ('@app.get("/restream")', "GET restream"),
            ('@app.post("/restream")', "POST restream"),
            ('@app.get("/abr/master.m3u8")', "GET master.m3u8"),
            ('@app.post("/vod/convert")', "POST convert"),
            ('@app.post("/snapshot")', "POST snapshot"),
            ('@app.post("/clip")', "POST clip"),
            ('@app.get("/encoder")', "GET encoder config"),
            ('@app.put("/encoder")', "PUT encoder config"),
            ('@app.post("/encoder/reset")', "POST encoder reset"),
        ]:
            c.check(f"API có {label}", ep in t)
        c.check("API parse XML stat", "ElementTree" in t)
        c.check("API có CORS", "CORSMiddleware" in t)
        c.check("API chống path traversal", "_safe_name" in t)
        c.check("API whitelist codec video", "ALLOWED_VCODEC" in t)
        c.check("API whitelist codec audio", "ALLOWED_ACODEC" in t)
        c.check("API ép fMP4 cho VP9/Opus", "FMP4_ONLY" in t)
        c.check("API tự dọn bản ghi", "_prune_records" in t)
        c.check("API có endpoint prune", '@app.post("/records/prune")' in t)
        c.check("API giới hạn dung lượng record", "RECORD_MAX_TOTAL_MB" in t)


def test_docs(c: Checker) -> None:
    c.section("Tài liệu")
    for f, label in [
        ("README.md", "README"),
        ("docs/BAO_CAO.md", "báo cáo"),
        ("docs/HUONG_DAN.md", "hướng dẫn"),
        ("docs/BAO_CAO.html", "báo cáo HTML"),
        ("deploy/nginx.service", "systemd unit (mục B.3)"),
        (".gitignore", "gitignore"),
        ("start.bat", "start.bat"),
        ("stop.bat", "stop.bat"),
    ]:
        p = ROOT / f
        c.check(f"tồn tại {label}", p.exists(), f)
        if p.exists() and p.suffix == ".md":
            c.check(f"{label} có nội dung", p.stat().st_size > 1000,
                    f"{p.stat().st_size} bytes")

    readme = ROOT / "README.md"
    if readme.exists():
        t = readme.read_text(encoding="utf-8")
        for needle, label in [
            ("VOD qua RTMP", "chức năng 1"),
            ("VOD qua HLS", "chức năng 2"),
            ("Livestream qua HLS", "chức năng 3"),
            ("Camera", "chức năng 4"),
            ("OBS", "chức năng 5"),
            ("YouTube", "chức năng 6"),
            ("Facebook", "chức năng 7"),
            ("Adaptive", "chức năng 8-9"),
            ("Record", "chức năng 10"),
            ("Thống kê", "chức năng 11"),
        ]:
            c.check(f"README nhắc {label}", needle in t)

    bao_cao = ROOT / "docs" / "BAO_CAO.md"
    if bao_cao.exists():
        t = bao_cao.read_text(encoding="utf-8")
        for needle, label in [
            ("Thông tin nhóm", "thông tin nhóm"),
            ("Bảng phân công", "phân công"),
            ("Bảng chức năng đã thực hiện", "bảng chức năng"),
            ("Kết luận", "kết luận"),
            ("Tài liệu tham khảo", "tham khảo"),
        ]:
            c.check(f"báo cáo có {label}", needle in t)


def main() -> int:
    print(f"\n{CYAN}═══ KIỂM TRA TĨNH PROJECT ═══{RESET}")
    c = Checker()
    test_nginx_conf(c)
    test_docker(c)
    test_web(c)
    test_python(c)
    test_docs(c)

    total = c.passed + c.failed
    print(f"\n{CYAN}{'─' * 60}{RESET}")
    if c.failed == 0:
        print(f"  {GREEN}✅ TẤT CẢ {total} KIỂM TRA ĐỀU ĐẠT{RESET}")
    else:
        print(f"  {RED}❌ {c.failed}/{total} kiểm tra thất bại{RESET}")
        for f in c.failures:
            print(f"     • {f}")
    print(f"{CYAN}{'─' * 60}{RESET}\n")
    return 0 if c.failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
