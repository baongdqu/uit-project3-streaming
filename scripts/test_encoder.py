#!/usr/bin/env python3
"""
test_encoder.py — Kiểm thử tính năng "cấu hình độ phân giải & chuẩn nén".

Chứng minh hệ thống cho phép người dùng đổi:
  • chuẩn nén video  (H.264 / H.265 / VP9 / AV1)
  • chuẩn nén audio  (AAC / MP3 / Opus)
  • kiểu segment     (MPEG-TS / fMP4)
  • thang độ phân giải + bitrate (1–4 mức)

Cách chạy:
    py -3 scripts/test_encoder.py                  # đủ 4 kịch bản
    py -3 scripts/test_encoder.py --skip-fmp4      # bỏ kịch bản fMP4
    py -3 scripts/test_encoder.py --no-restart     # không tự restart nguồn

Script cần một luồng live đang chạy (vd `docker compose --profile demo up -d
test-source`). Sau khi đổi cấu hình, nginx-rtmp chỉ áp dụng cho lần publish
kế tiếp, nên script restart container nguồn (tương đương Stop → Start trong OBS).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time

import httpx

BASE = "http://localhost"
GREEN, RED, YELLOW, CYAN, DIM, RESET = (
    "\033[92m", "\033[91m", "\033[93m", "\033[96m", "\033[2m", "\033[0m"
)


# ----------------------------------------------------------------------
def api(path: str, method: str = "GET", body=None, timeout: int = 60,
        retries: int = 3):
    """Gọi control-api (qua proxy nginx) với retry chống rỗng/thời vụ."""
    url = BASE + "/api" + path
    last = ""
    for attempt in range(retries):
        try:
            if method == "GET":
                r = httpx.get(url, timeout=timeout)
            elif method == "POST":
                r = httpx.post(url, json=body, timeout=timeout)
            elif method == "PUT":
                r = httpx.put(url, json=body, timeout=timeout)
            else:
                r = httpx.request(method, url, json=body, timeout=timeout)
            if not r.content:
                last = "body rỗng"
                time.sleep(1.5)
                continue
            try:
                return r.status_code, r.json()
            except Exception:
                last = f"không phải JSON: {r.text[:120]}"
                time.sleep(1.5)
                continue
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
            time.sleep(1.5)
    return 0, last


def http_text(path: str, timeout: int = 30) -> str:
    for _ in range(3):
        try:
            r = httpx.get(BASE + path, timeout=timeout)
            if r.text:
                return r.text
        except Exception:  # noqa: BLE001
            pass
        time.sleep(1)
    return ""


def ffprobe(path: str) -> dict | None:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,width,height,sample_rate",
         "-of", "json", BASE + path],
        capture_output=True, text=True, timeout=90,
    )
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except Exception:
        return None


def first_segment(playlist_uri: str) -> str | None:
    """Lấy URI của segment cuối trong playlist rendition.

    ffprobe trên playlist live rất dễ treo (phải đợi segment mới). Probe
    thẳng file segment thì nhanh và tất định.
    """
    txt = http_text(playlist_uri)
    if not txt:
        return None
    base_dir = playlist_uri.rsplit("/", 1)[0]
    segs = [l.strip() for l in txt.splitlines()
            if l.strip() and not l.startswith("#")]
    if not segs:
        return None
    return f"{base_dir}/{segs[-1]}"


def master() -> str:
    try:
        return http_text("/api/abr/master.m3u8")
    except Exception:
        return ""


def wait_master(count: int, timeout: int = 150) -> str:
    """Chờ master playlist có >= count rendition."""
    end = time.time() + timeout
    txt = ""
    while time.time() < end:
        txt = master()
        if txt.count("#EXT-X-STREAM-INF") >= count:
            return txt
        time.sleep(4)
    return txt


def restart_source(container: str) -> bool:
    try:
        r = subprocess.run(["docker", "restart", container],
                           capture_output=True, text=True, timeout=120)
        return r.returncode == 0
    except Exception:
        return False


def put(cfg: dict) -> tuple[int, dict]:
    return api("/encoder", "PUT", cfg)


def base_cfg(**over) -> dict:
    cfg = {
        "vcodec": "libx264",
        "acodec": "aac",
        "preset": "ultrafast",
        "profile": "main",
        "tune": "zerolatency",
        "segment_type": "mpegts",
        "gop": 60,
        "ladder": [
            {"height": 720, "bitrate": "1200k", "maxrate": "1320k",
             "bufsize": "2400k", "audio_bitrate": "96k"},
            {"height": 480, "bitrate": "700k", "maxrate": "770k",
             "bufsize": "1400k", "audio_bitrate": "64k"},
        ],
    }
    cfg.update(over)
    return cfg


# ----------------------------------------------------------------------
def scenarios(skip_fmp4: bool) -> list[dict]:
    out = [
        {
            "name": "H.265/HEVC · 2 mức 720p+480p",
            "cfg": base_cfg(vcodec="libx265"),
            "expect_renditions": 2,
            "expect_vcodec": {"hevc"},
            "expect_heights": {720, 480},
        },
        {
            "name": "H.264 + audio MP3 · 2 mức",
            "cfg": base_cfg(acodec="libmp3lame"),
            "expect_renditions": 2,
            "expect_acodec": {"mp3"},
            "expect_heights": {720, 480},
        },
    ]
    if not skip_fmp4:
        out.append({
            "name": "fMP4 segment (init.mp4 + .m4s) · 1 mức 540p",
            "cfg": base_cfg(segment_type="fmp4", ladder=[
                {"height": 540, "bitrate": "900k", "maxrate": "990k",
                 "bufsize": "1800k", "audio_bitrate": "96k"},
            ]),
            "expect_renditions": 1,
            "expect_heights": {540},
            "expect_fmp4": True,
        })
    out.append({
        "name": "Khôi phục mặc định H.264 · 3 mức 1080/720/360",
        "cfg": None,   # reset
        "expect_renditions": 3,
        "expect_vcodec": {"h264"},
        # Nguồn demo là 720p và hệ thống KHÔNG upscale, nên mức "1080p"
        # thực tế ra 720p — chỉ kiểm tra số rendition + codec.
        "expect_heights": None,
    })
    return out


def run_scenario(sc: dict, source: str, do_restart: bool) -> bool:
    print(f"\n{CYAN}▸ {sc['name']}{RESET}")

    if sc["cfg"] is None:
        s, d = api("/encoder/reset", "POST")
    else:
        s, d = put(sc["cfg"])

    if s != 200:
        print(f"  {RED}❌ API trả {s}: {str(d)[:200]}{RESET}")
        return False
    cfg = (d or {}).get("config") or {}
    print(f"  {DIM}đã lưu: {cfg.get('vcodec')} + {cfg.get('acodec')} · "
          f"{[e['height'] for e in cfg.get('ladder', [])]} · "
          f"{cfg.get('segment_type')}{RESET}")

    if do_restart:
        if not restart_source(source):
            print(f"  {YELLOW}⚠️  không restart được container '{source}'"
                  f" — hãy publish lại luồng thủ công{RESET}")
        else:
            print(f"  {DIM}đã restart nguồn '{source}' để áp dụng cấu hình{RESET}")

    txt = wait_master(sc["expect_renditions"])
    n = txt.count("#EXT-X-STREAM-INF")
    if n < sc["expect_renditions"]:
        print(f"  {RED}❌ chỉ có {n}/{sc['expect_renditions']} rendition{RESET}")
        return False
    print(f"  {GREEN}✅ master có {n} rendition{RESET}")

    uris = [l.strip() for l in txt.splitlines() if l.strip().startswith("/abr/")]
    ok = True
    heights_seen: set[int] = set()
    for uri in uris:
        if sc.get("expect_fmp4"):
            # fMP4: kiểm tra cấu trúc playlist, không probe m4s đơn lẻ
            pl = http_text(uri)
            has_map = "#EXT-X-MAP" in pl
            has_m4s = any(s.endswith(".m4s") for s in pl.splitlines())
            print(f"  {'✅' if has_map and has_m4s else '❌'} {uri:26} "
                  f"fMP4: EXT-X-MAP={has_map}, .m4s={has_m4s}")
            ok = ok and has_map and has_m4s
            continue

        seg = first_segment(uri)
        if not seg:
            print(f"  {RED}❌ chưa có segment trong {uri}{RESET}")
            ok = False
            continue
        info = ffprobe(seg)
        if not info:
            print(f"  {RED}❌ ffprobe lỗi: {seg}{RESET}")
            ok = False
            continue
        vs = [x for x in info.get("streams", []) if x.get("codec_type") == "video"]
        aus = [x for x in info.get("streams", []) if x.get("codec_type") == "audio"]
        if not vs:
            print(f"  {RED}❌ không có video trong {seg}{RESET}")
            ok = False
            continue
        v = vs[0]
        heights_seen.add(int(v["height"]))
        a = aus[0] if aus else {}
        print(f"  {GREEN}✅{RESET} {uri:26} "
              f"{v['codec_name']:5} {v['width']}×{v['height']}"
              f"  audio={a.get('codec_name', '—')} {a.get('sample_rate', '')}")

        if sc.get("expect_vcodec") and v["codec_name"] not in sc["expect_vcodec"]:
            print(f"     {RED}❌ codec {v['codec_name']} không như mong đợi "
                  f"{sc['expect_vcodec']}{RESET}")
            ok = False
        if sc.get("expect_acodec") and a.get("codec_name") not in sc["expect_acodec"]:
            print(f"     {RED}❌ audio {a.get('codec_name')} không như mong đợi "
                  f"{sc['expect_acodec']}{RESET}")
            ok = False

    if (sc.get("expect_heights") and heights_seen
            and heights_seen != sc["expect_heights"]):
        print(f"  {RED}❌ độ phân giải {sorted(heights_seen)} ≠ "
              f"{sorted(sc['expect_heights'])}{RESET}")
        ok = False
    elif sc.get("expect_heights") and not heights_seen and not sc.get("expect_fmp4"):
        print(f"  {RED}❌ không đo được độ phân giải nào{RESET}")
        ok = False

    return ok


# ----------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="Kiểm thử cấu hình mã hoá")
    ap.add_argument("--source", default="test-source",
                    help="container nguồn cần restart (mặc định test-source)")
    ap.add_argument("--no-restart", action="store_true",
                    help="không tự restart nguồn")
    ap.add_argument("--skip-fmp4", action="store_true",
                    help="bỏ kịch bản fMP4 (nhanh hơn)")
    args = ap.parse_args()

    print(f"\n{CYAN}═══ KIỂM THỬ CẤU HÌNH MÃ HOÁ ═══{RESET}")

    s, cfg = api("/encoder")
    if s != 200:
        print(f"{RED}❌ Không gọi được /api/encoder ({s}){RESET}")
        return 1
    print(f"{DIM}Hiện tại: {cfg['vcodec']} + {cfg['acodec']} · "
          f"{[e['height'] for e in cfg['ladder']]}{RESET}")

    results = []
    for sc in scenarios(args.skip_fmp4):
        try:
            ok = run_scenario(sc, args.source, not args.no_restart)
        except Exception as exc:  # noqa: BLE001
            print(f"  {RED}❌ lỗi: {exc}{RESET}")
            ok = False
        results.append((sc["name"], ok))

    print(f"\n{CYAN}{'─' * 66}{RESET}")
    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"  {'✅' if ok else '❌'} {name}")
    print(f"\n  KẾT QUẢ: {GREEN if passed == len(results) else YELLOW}"
          f"{passed}/{len(results)}{RESET} kịch bản đạt")
    print(f"{CYAN}{'─' * 66}{RESET}\n")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
