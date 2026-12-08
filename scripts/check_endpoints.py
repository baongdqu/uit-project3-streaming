"""Kiểm tra toàn bộ endpoint mà web player sử dụng."""
import codecs
import json
import sys
import urllib.error
import urllib.request

BASE = "http://localhost"

CHECKS = [
    ("GET", "/", "web player"),
    ("GET", "/manifest.webmanifest", "pwa manifest"),
    ("GET", "/sw.js", "service worker"),
    ("GET", "/qr.html", "trang QR di động"),
    ("GET", "/icons/icon-192.png", "pwa icon 192"),
    ("GET", "/icons/icon-512.png", "pwa icon 512"),
    ("GET", "/vod-videojs.html", "video.js player"),
    ("GET", "/vendor/video.min.js", "video.js lib"),
    ("GET", "/vendor/video-js.min.css", "video.js css"),
    ("GET", "/style.css", "css"),
    ("GET", "/app.js", "js"),
    ("GET", "/poster-live.svg", "poster"),
    ("GET", "/healthz", "health"),
    ("GET", "/stat", "stat html"),
    ("GET", "/stat.xml", "stat xml"),
    ("GET", "/nginx_status", "stub_status"),
    ("GET", "/api/health", "api health"),
    ("GET", "/api/status", "api status"),
    ("GET", "/api/streams", "api streams"),
    ("GET", "/api/vod", "api vod"),
    ("GET", "/api/records", "api records"),
    ("GET", "/api/restream", "api restream"),
    ("GET", "/api/encoder", "api encoder"),
    ("GET", "/api/abr/master.m3u8", "abr master"),
    ("GET", "/api/docs", "swagger"),
    ("GET", "/live/stream/index.m3u8", "hls live"),
    ("GET", "/abr/360/index.m3u8", "abr 360"),
    ("GET", "/abr/720/index.m3u8", "abr 720"),
    ("GET", "/abr/1080/index.m3u8", "abr 1080"),
    ("GET", "/vod/sample/index.m3u8", "hls vod"),
    ("GET", "/media/vod/sample.mp4", "mp4 goc"),
]


def head(method: str, path: str) -> tuple[int, int]:
    req = urllib.request.Request(BASE + path, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, len(r.read())
    except urllib.error.HTTPError as e:
        return e.code, 0
    except Exception as e:  # noqa: BLE001
        print(f"    ERR {path}: {e}")
        return 0, 0


def main() -> int:
    print(f"\n═══ KIỂM TRA ENDPOINT ({BASE}) ═══\n")
    ok = 0
    fail = []
    for method, path, label in CHECKS:
        status, size = head(method, path)
        good = status in (200, 206, 204)
        mark = "✅" if good else "❌"
        print(f"  {mark} {method:4} {path:32} {label:14} {status} {size} bytes")
        if good:
            ok += 1
        else:
            fail.append(f"{method} {path} -> {status}")

    # CORS preflight
    req = urllib.request.Request(BASE + "/live/stream/index.m3u8", method="OPTIONS")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            cors = r.status
    except urllib.error.HTTPError as e:
        cors = e.code
    except Exception:
        cors = 0
    good = cors in (200, 204)
    print(f"\n  {'✅' if good else '❌'} OPTIONS /live/stream/index.m3u8  CORS preflight  {cors}")
    if good:
        ok += 1
    else:
        fail.append(f"OPTIONS -> {cors}")

    total = len(CHECKS) + 1
    print(f"\n{'─'*64}")
    print(f"  KẾT QUẢ: {ok}/{total} endpoint OK")
    for f in fail:
        print(f"    ❌ {f}")
    print(f"{'─'*64}\n")
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(main())
