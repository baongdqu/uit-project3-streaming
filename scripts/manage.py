#!/usr/bin/env python3
"""
manage.py — Công cụ quản lý hệ thống streaming (một lệnh cho mọi thứ).

    py -3 scripts/manage.py up          # build + start stack (nginx + API)
    py -3 scripts/manage.py demo        # up + nguồn giả lập + mock ingest
    py -3 scripts/manage.py down        # dừng tất cả
    py -3 scripts/manage.py status      # trạng thái container + luồng
    py -3 scripts/manage.py logs        # xem log nginx
    py -3 scripts/manage.py test        # chạy verify.py
    py -3 scripts/manage.py sample      # tạo video VOD mẫu + convert HLS
    py -3 scripts/manage.py clean       # xoá container + volume
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DC = ["docker", "compose"]


def run(args: list[str], **kw) -> int:
    print(f"\033[96m$ {' '.join(args)}\033[0m")
    return subprocess.call(args, cwd=ROOT, **kw)


def out(args: list[str]) -> str:
    r = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    return (r.stdout or "") + (r.stderr or "")


def cmd_up(args) -> int:
    rc = run(DC + ["up", "-d", "--build"])
    if rc:
        return rc
    print("\n⏳ Chờ service healthy…")
    run(DC + ["ps"])
    print("\n✅ Sẵn sàng:")
    print("   🎬 Web player : http://localhost/")
    print("   📊 Thống kê   : http://localhost/stat")
    print("   🔌 API docs   : http://localhost/api/docs")
    print("   📡 RTMP ingest: rtmp://localhost:1935/live/stream")
    return 0


def cmd_demo(args) -> int:
    rc = run(DC + ["--profile", "demo", "up", "-d", "--build"])
    if rc:
        return rc
    print("\n✅ Demo đang chạy:")
    print("   • Nguồn giả lập testsrc → /live/stream (vào tab Livestream để xem)")
    print("   • mock-ingest nhận restream tại rtmp://mock-ingest:1935/live/*")
    return 0


def cmd_down(args) -> int:
    return run(DC + ["--profile", "demo", "down"])


def cmd_clean(args) -> int:
    run(DC + ["--profile", "demo", "down", "-v", "--remove-orphans"])
    run(["docker", "rmi", "-f", "uit/streaming-nginx:1.0",
         "uit/streaming-control-api:1.0", "uit/streaming-test-source:1.0"])
    return 0


def cmd_status(args) -> int:
    run(DC + ["ps"])
    import httpx
    try:
        st = httpx.get("http://localhost/api/status", timeout=8).json()
        print(f"\n🟢 nginx {st['nginx_version']}")
        print(f"   bw_in={st['server']['bw_in_bps']} bps  "
              f"bw_out={st['server']['bw_out_bps']} bps")
        if not st["streams"]:
            print("   ⚪ Không có luồng nào đang live")
        for s in st["streams"]:
            tag = "🔴 LIVE" if s["publishing"] else "▶️  view"
            print(f"   {tag} [{s['app']}] {s['name']} — "
                  f"{s['video']['width']}x{s['video']['height']} "
                  f"{s['video']['codec']} "
                  f"{s['video']['bitrate_kbps']:.0f}kbps · "
                  f"{s['nclients']} client")
        abr = st["hls"]["abr_available"]
        print(f"   ABR: {[k for k, v in abr.items() if v] or 'chưa sẵn sàng'}")
    except Exception as exc:
        print(f"❌ Không gọi được API: {exc}")
    return 0


def cmd_logs(args) -> int:
    return run(DC + ["logs", "-f", "streaming"])


def cmd_test(args) -> int:
    return run([sys.executable, str(ROOT / "scripts" / "verify.py")] +
               (["--quick"] if args.quick else []))


def cmd_public(args) -> int:
    """Mở hệ thống ra internet bằng ngrok (HTTPS cho web + TCP cho RTMP)."""
    import os
    import time

    import httpx

    global_cfg = os.path.join(
        os.environ.get("LOCALAPPDATA", ""), "ngrok", "ngrok.yml")
    conf = ROOT / "deploy" / "ngrok.yml"

    # đã có tunnel đang chạy?
    try:
        data = httpx.get("http://127.0.0.1:4040/api/tunnels", timeout=4).json()
        if data.get("tunnels"):
            print("ℹ️  ngrok đang chạy sẵn — dùng lại tunnel hiện có.")
            return _print_tunnels(data)
    except Exception:
        pass

    args_ngrok = ["ngrok", "start", "--all"]
    if os.path.exists(global_cfg):
        args_ngrok += ["--config", global_cfg]
    args_ngrok += ["--config", str(conf)]

    print(f"\033[96m$ {' '.join(args_ngrok)}\033[0m")
    subprocess.Popen(
        args_ngrok, cwd=str(ROOT),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )

    print("⏳ Chờ ngrok thiết lập tunnel…")
    for _ in range(30):
        time.sleep(1)
        try:
            data = httpx.get("http://127.0.0.1:4040/api/tunnels", timeout=4).json()
            if len(data.get("tunnels", [])) >= 1:
                return _print_tunnels(data)
        except Exception:
            continue

    print("❌ Không lấy được tunnel. Kiểm tra: ngrok config / đăng nhập.")
    return 1


def _print_tunnels(data: dict) -> int:
    web = rtmp = None
    for t in data.get("tunnels", []):
        url = t.get("public_url", "")
        if url.startswith("https://"):
            web = url
        elif url.startswith("tcp://"):
            rtmp = url

    print("\n✅ ĐÃ MỞ RA INTERNET\n")
    if web:
        print(f"  🌐 Web (điện thoại/4G) : \033[92m{web}/\033[0m")
    if rtmp:
        print(f"  📡 RTMP (OBS/Larix)    : \033[92m{rtmp}/live/<ten>\033[0m")
        print(f"     ví dụ publish       : ffmpeg ... -f flv {rtmp}/live/remote")
    print("\n  📱 Trang QR để quét bằng điện thoại:")
    if web:
        print(f"     {web}/qr.html")
    print("\n  ⚠️  Link ngrok đổi mỗi lần chạy lại (bản miễn phí).")
    print("     Dừng: ngrok sẽ tắt khi bạn đóng tiến trình/khởi động lại máy.\n")
    return 0


def cmd_clean_records(args) -> int:
    """Dọn bản ghi cũ để giải phóng ổ đĩa (tránh containerd SIGBUS)."""
    import httpx
    try:
        r = httpx.post(
            "http://localhost/api/records/prune",
            params={"keep": args.keep, "max_mb": args.max_mb},
            timeout=120,
        )
        r.raise_for_status()
        d = r.json()
        freed = d.get("freed_bytes", 0) / (1024 ** 3)
        print(f"\n✅ Đã xoá {d.get('deleted', 0)} file, "
              f"giải phóng {freed:.2f} GB, còn {d.get('kept', 0)} file "
              f"({d.get('total_bytes', 0) / (1024 ** 3):.2f} GB)")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"❌ Không gọi được API: {exc}")
        print("   Thử trực tiếp trong container:")
        print(f"   docker compose exec streaming sh -c "
              f"\"ls -t /var/media/records/*.flv | tail -n +{args.keep + 1} | xargs -r rm -f\"")
        return 1


def cmd_sample(args) -> int:
    print("\033[96m▸ Tạo video VOD mẫu 30s…\033[0m")
    run(DC + ["exec", "-T", "streaming", "sh", "-c",
              "ffmpeg -hide_banner -loglevel error -y "
              "-f lavfi -i testsrc2=size=1280x720:rate=25 "
              "-f lavfi -i sine=frequency=440:sample_rate=44100 "
              "-t 30 -c:v libx264 -preset veryfast -pix_fmt yuv420p -b:v 1500k "
              "-c:a aac -b:a 128k /var/media/vod/sample.mp4"])

    print("\033[96m▸ Convert sang HLS (giống lệnh trong tài liệu)…\033[0m")
    run(DC + ["exec", "-T", "streaming", "sh", "-c",
              "mkdir -p /var/hls/vod/sample && ffmpeg -hide_banner -loglevel error -y "
              "-i /var/media/vod/sample.mp4 -profile:v baseline -level 3.0 "
              "-s 720x400 -start_number 0 -hls_time 6 -hls_list_size 0 -strict -2 "
              "-hls_segment_filename /var/hls/vod/sample/seg_%05d.ts "
              "-f hls /var/hls/vod/sample/index.m3u8"])

    print("\n✅ Xong:")
    print("   VOD RTMP : rtmp://localhost:1935/vod/sample.mp4")
    print("   VOD HLS  : http://localhost/vod/sample/index.m3u8")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Quản lý hệ thống streaming")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("up", help="build + start stack").set_defaults(fn=cmd_up)
    sub.add_parser("demo", help="up + nguồn giả lập + mock ingest").set_defaults(fn=cmd_demo)
    sub.add_parser("down", help="dừng stack").set_defaults(fn=cmd_down)
    sub.add_parser("clean", help="xoá container + volume + image").set_defaults(fn=cmd_clean)
    sub.add_parser("status", help="trạng thái").set_defaults(fn=cmd_status)
    sub.add_parser("logs", help="log nginx").set_defaults(fn=cmd_logs)
    sub.add_parser("sample", help="tạo VOD mẫu + HLS").set_defaults(fn=cmd_sample)
    p_clr = sub.add_parser("clean-records", help="dọn bản ghi cũ, giải phóng ổ")
    p_clr.add_argument("--keep", type=int, default=10, help="giữ N file mới nhất")
    p_clr.add_argument("--max-mb", type=int, default=1024, help="tổng dung lượng tối đa (MB)")
    p_clr.set_defaults(fn=cmd_clean_records)
    sub.add_parser("public", help="mở ra internet bằng ngrok (web + RTMP)").set_defaults(fn=cmd_public)
    p_test = sub.add_parser("test", help="chạy verify.py")
    p_test.add_argument("--quick", action="store_true")
    p_test.set_defaults(fn=cmd_test)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
