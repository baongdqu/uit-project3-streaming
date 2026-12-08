#!/usr/bin/env python3
"""
demo_source.py — Giả lập nguồn livestream trên máy host (Windows/Linux/macOS).

Các chế độ:
    testsrc  : đồng hồ + tone (mặc định)      → /live/stream
    camera   : webcam thật (DirectShow/AVF/…)  → /live/cam1
    screen   : quay màn hình                   → /live/screen
    file     : phát lại file video              → /live/<ten>

Ví dụ:
    py -3 scripts/demo_source.py testsrc --seconds 60
    py -3 scripts/demo_source.py camera
    py -3 scripts/demo_source.py screen --seconds 30
"""
from __future__ import annotations

import argparse
import platform
import re
import subprocess
import sys

RTMP = "rtmp://{host}:1935/live/{name}"


def list_cameras() -> list[str]:
    system = platform.system()
    try:
        if system == "Windows":
            r = subprocess.run(
                ["ffmpeg", "-hide_banner", "-list_devices", "true",
                 "-f", "dshow", "-i", "dummy"],
                capture_output=True, text=True, timeout=30,
            )
            return re.findall(r'"([^"]+)" \(video\)', r.stderr)
        if system == "Darwin":
            r = subprocess.run(
                ["ffmpeg", "-hide_banner", "-f", "avfoundation",
                 "-list_devices", "true", "-i", ""],
                capture_output=True, text=True, timeout=30,
            )
            return re.findall(r"\[(\d+)\] (.+)", r.stderr)
        r = subprocess.run(
            ["ffmpeg", "-hide_banner", "-sources", "v4l2", "-f", "v4l2", "-i", "/dev/video0"],
            capture_output=True, text=True, timeout=20,
        )
        return ["/dev/video0"]
    except Exception:
        return []


def build_args(mode: str, url: str, size: str, fps: int,
               seconds: int | None, file: str | None) -> list[str]:
    system = platform.system()
    base = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostdin"]

    encode = [
        "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
        "-profile:v", "main", "-pix_fmt", "yuv420p",
        "-g", "60", "-keyint_min", "60", "-b:v", "2000k", "-maxrate", "2200k",
        "-bufsize", "4000k",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
        "-f", "flv", url,
    ]

    if mode == "testsrc":
        args = base + [
            "-re",
            "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={fps}",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
        ] + encode
        if seconds:
            args = args[:-4] + ["-t", str(seconds)] + args[-4:]
        return args

    if mode == "camera":
        cams = list_cameras()
        if not cams:
            print("❌ Không tìm thấy camera nào.")
            sys.exit(2)
        cam = cams[0]
        if isinstance(cam, tuple):
            cam = cam[0]
        print(f"🎥 Dùng camera: {cam}")
        if system == "Windows":
            return base + [
                "-f", "dshow", "-rtbufsize", "200M", "-i", f"video={cam}",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
                "-vf", f"scale={size.split('x')[0]}:-2",
            ] + encode
        if system == "Darwin":
            return base + [
                "-f", "avfoundation", "-framerate", str(fps), "-i", f"{cam}:0",
                "-vf", f"scale={size.split('x')[0]}:-2",
            ] + encode
        return base + [
            "-f", "v4l2", "-framerate", str(fps), "-i", cam,
            "-vf", f"scale={size.split('x')[0]}:-2",
        ] + encode

    if mode == "screen":
        if system == "Windows":
            return base + [
                "-f", "gdigrab", "-framerate", str(fps), "-i", "desktop",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
                "-vf", f"scale={size.split('x')[0]}:-2",
            ] + encode
        if system == "Darwin":
            return base + [
                "-f", "avfoundation", "-framerate", str(fps), "-i", "1:none",
                "-vf", f"scale={size.split('x')[0]}:-2",
            ] + encode
        return base + [
            "-f", "x11grab", "-framerate", str(fps), "-i", ":0.0",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
            "-vf", f"scale={size.split('x')[0]}:-2",
        ] + encode

    if mode == "file":
        if not file:
            print("❌ Chế độ file cần --file <đường dẫn>")
            sys.exit(2)
        args = base + ["-re", "-stream_loop", "-1", "-i", file] + encode
        if seconds:
            args = args[:-4] + ["-t", str(seconds)] + args[-4:]
        return args

    raise ValueError(f"mode không hợp lệ: {mode}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Giả lập nguồn livestream → RTMP")
    ap.add_argument("mode", nargs="?", default="testsrc",
                    choices=["testsrc", "camera", "screen", "file"])
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--name", default=None, help="stream key (mặc định theo mode)")
    ap.add_argument("--size", default="1280x720")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--seconds", type=int, default=None, help="0/không set = chạy mãi")
    ap.add_argument("--file", default=None)
    ap.add_argument("--list-cameras", action="store_true")
    args = ap.parse_args()

    if args.list_cameras:
        cams = list_cameras()
        if not cams:
            print("Không tìm thấy thiết bị nào.")
            return 1
        for c in cams:
            print(f"  🎥 {c}")
        return 0

    name = args.name or {"camera": "cam1", "screen": "screen"}.get(args.mode, "stream")
    url = RTMP.format(host=args.host, name=name)
    cmd = build_args(args.mode, url, args.size, args.fps, args.seconds, args.file)

    print(f"🚀 mode={args.mode}  →  {url}")
    print(f"   {subprocess.list2cmdline(cmd)}")
    print("   (Ctrl+C để dừng)\n")
    try:
        return subprocess.call(cmd)
    except KeyboardInterrupt:
        print("\n⏹️  Đã dừng.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
