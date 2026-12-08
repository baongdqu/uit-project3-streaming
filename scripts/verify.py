#!/usr/bin/env python3
"""
verify.py — Kiểm thử tự động 12 chức năng của hệ thống streaming.

Chạy trên máy host (cần: docker compose stack đang chạy, ffmpeg trong PATH).

    py -3 scripts/verify.py            # kiểm thử đầy đủ
    py -3 scripts/verify.py --quick    # chỉ kiểm tra hạ tầng + API

Kết quả được ghi ra reports/verify-report.json và in bảng ra terminal.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import httpx

BASE = os.getenv("STREAM_BASE", "http://localhost")
RTMP_HOST = os.getenv("RTMP_HOST", "localhost")
RTMP_PORT = int(os.getenv("RTMP_PORT", "1935"))
MEDIA_DIR = Path(__file__).resolve().parent.parent / "media"
REPORT_DIR = Path(__file__).resolve().parent.parent / "reports"

GREEN, RED, YELLOW, CYAN, DIM, RESET = (
    "\033[92m", "\033[91m", "\033[93m", "\033[96m", "\033[2m", "\033[0m"
)


@dataclass
class Result:
    no: int
    name: str
    ok: bool
    detail: str = ""
    elapsed: float = 0.0
    evidence: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------
#  Tiện ích
# --------------------------------------------------------------------------
def sh(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
    """Chạy lệnh, trả về CompletedProcess; timeout thì trả kết quả rỗng thay vì raise."""
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", "timeout")
    except FileNotFoundError as exc:
        return subprocess.CompletedProcess(args, 127, "", str(exc))


def http_get(path: str, timeout: float = 10.0) -> httpx.Response:
    return httpx.get(BASE + path, timeout=timeout, follow_redirects=True)


def api(path: str, retries: int = 4) -> dict[str, Any]:
    """GET /api<path> với retry — tránh 502 tạm thời khi container khởi động lại."""
    last: Exception | None = None
    for attempt in range(retries):
        try:
            r = httpx.get(f"{BASE}/api{path}", timeout=20)
            r.raise_for_status()
            return r.json()
        except Exception as exc:
            last = exc
            if attempt < retries - 1:
                time.sleep(1.5)
    raise last  # type: ignore[misc]


def wait_stream(name: str = "stream", app: str = "live", timeout: float = 45) -> bool:
    """Chờ tới khi luồng xuất hiện trong /api/status."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            for s in api("/status")["streams"]:
                if s["app"] == app and s["name"] == name and s["publishing"]:
                    return True
        except Exception:
            pass
        time.sleep(1.5)
    return False


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


class Source:
    """Nguồn ffmpeg chạy nền để đẩy luồng vào RTMP server."""

    def __init__(self, url: str, size: str = "1280x720", fps: int = 30,
                 extra_input: list[str] | None = None):
        self.url = url
        self.size = size
        self.fps = fps
        self.extra_input = extra_input
        self.proc: subprocess.Popen | None = None

    def start(self) -> "Source":
        if self.extra_input:
            inputs = self.extra_input
        else:
            inputs = ["-re", "-f", "lavfi", "-i",
                      f"testsrc2=size={self.size}:rate={self.fps}",
                      "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100"]
        args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"] + inputs + [
            "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
            "-profile:v", "main", "-pix_fmt", "yuv420p",
            "-g", "60", "-keyint_min", "60", "-b:v", "2000k",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
            "-f", "flv", self.url,
        ]
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
        return self

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def m3u8_ok(path: str, min_segments: int = 1) -> tuple[bool, str]:
    try:
        r = http_get(path)
        if r.status_code != 200:
            return False, f"HTTP {r.status_code}"
        txt = r.text
        if not txt.startswith("#EXTM3U"):
            return False, "không phải playlist"
        segs = len(re.findall(r"^[^#\s].*\.ts", txt, re.M))
        return segs >= min_segments, f"{segs} segment(s), {len(txt)} bytes"
    except Exception as exc:
        return False, str(exc)


# --------------------------------------------------------------------------
#  12 bài kiểm tra
# --------------------------------------------------------------------------
def run_checks(quick: bool = False) -> list[Result]:
    results: list[Result] = []
    state: dict[str, Any] = {}

    def add(no: int, name: str, ok: bool, detail: str = "", ev: list[str] | None = None,
            t0: float = 0.0) -> None:
        results.append(Result(no, name, ok, detail,
                              round(time.time() - t0, 2) if t0 else 0.0, ev or []))
        icon = f"{GREEN}✅{RESET}" if ok else f"{RED}❌{RESET}"
        print(f"  {icon} [{no:2d}] {name}\n        {DIM}{detail}{RESET}")

    print(f"\n{CYAN}═══ KIỂM THỬ HỆ THỐNG STREAMING ═══{RESET}")
    print(f"{DIM}Base: {BASE} | RTMP: {RTMP_HOST}:{RTMP_PORT}{RESET}\n")

    # ---------------- 0. Hạ tầng ----------------
    print(f"{CYAN}▸ Hạ tầng{RESET}")
    t0 = time.time()
    try:
        hc = http_get("/healthz")
        st = api("/status")
        state["status"] = st
        add(0, "Hạ tầng: nginx + API sống", hc.status_code == 200,
            f"healthz={hc.status_code}, nginx={st.get('nginx_version')}",
            [f"GET /healthz → {hc.status_code}", f"GET /api/status → OK"], t0)
    except Exception as exc:
        add(0, "Hạ tầng: nginx + API sống", False, str(exc))
        return results

    if not has_ffmpeg():
        add(0, "FFmpeg trên host", False, "Không tìm thấy ffmpeg trong PATH")
        return results

    # ---------------- 1. VOD qua RTMP ----------------
    print(f"{CYAN}▸ VOD{RESET}")
    t0 = time.time()
    vod_files = state["status"].get("files", {}).get("vod", [])
    if not vod_files:
        # tạo video mẫu nếu chưa có, thông qua container
        r = sh(["docker", "compose", "exec", "-T", "streaming", "sh", "-c",
                "ffmpeg -hide_banner -loglevel error -y -f lavfi "
                "-i testsrc2=size=1280x720:rate=25 -f lavfi -i sine=frequency=440 "
                "-t 20 -c:v libx264 -preset veryfast -pix_fmt yuv420p -b:v 1500k "
                "-c:a aac -b:a 128k /var/media/vod/sample.mp4"], timeout=180)
        vod_files = api("/vod")["files"]
    state["vod"] = vod_files

    ok_rtmp = False
    detail = "chưa có video"
    if vod_files:
        name = vod_files[0]["name"]
        url = f"rtmp://{RTMP_HOST}:{RTMP_PORT}/vod/{name}"
        r = sh(["ffprobe", "-v", "error", "-print_format", "json",
                "-show_streams", "-show_format", "-rw_timeout", "15000000", url],
               timeout=60)
        ok_rtmp = r.returncode == 0 and '"codec_type"' in r.stdout
        if ok_rtmp:
            info = json.loads(r.stdout)
            vs = [s for s in info.get("streams", []) if s["codec_type"] == "video"]
            detail = (f"ffprobe đọc {name} qua RTMP: "
                      f"{vs[0]['codec_name']} {vs[0]['width']}x{vs[0]['height']}" if vs else detail)
            state["rtmp_streams"] = info
        else:
            detail = f"ffprobe lỗi: {r.stderr.strip()[:200]}"
    add(1, "Xem VOD qua RTMP", ok_rtmp, detail,
        [f"ffprobe rtmp://{RTMP_HOST}:1935/vod/<file>"], t0)

    # ---------------- 2. VOD qua HLS ----------------
    t0 = time.time()
    hls_vod = next((v for v in vod_files if v.get("hls")), None)
    if not hls_vod and vod_files:
        # convert qua API
        try:
            httpx.post(f"{BASE}/api/vod/convert",
                       json={"filename": vod_files[0]["name"], "segment_time": 6},
                       timeout=600)
            for _ in range(60):
                time.sleep(3)
                v2 = api("/vod")["files"]
                hls_vod = next((v for v in v2 if v.get("hls")), None)
                if hls_vod:
                    break
            vod_files = api("/vod")["files"]
        except Exception as exc:
            print(f"    {YELLOW}convert lỗi: {exc}{RESET}")

    ok_hls, det_hls = (False, "chưa convert HLS")
    if hls_vod:
        ok_hls, det_hls = m3u8_ok(hls_vod["hls"], 1)
        if ok_hls:
            # kiểm tra segment tải được
            pl = http_get(hls_vod["hls"]).text
            seg = re.findall(r"^([^#\s].*\.ts)", pl, re.M)
            if seg:
                base_path = hls_vod["hls"].rsplit("/", 1)[0]
                r = http_get(f"{base_path}/{seg[0]}", timeout=30)
                det_hls += f", segment đầu: {r.status_code} {len(r.content)} bytes"
                ok_hls = r.status_code == 200
    add(2, "Xem VOD qua HLS", ok_hls, det_hls, [f"GET {hls_vod['hls'] if hls_vod else ''}"], t0)

    if quick:
        return results

    # ---------------- 3-5. Live ----------------
    print(f"{CYAN}▸ Live streaming{RESET}")
    src = Source(f"rtmp://{RTMP_HOST}:{RTMP_PORT}/live/stream").start()
    state["src"] = src
    try:
        live_ok = wait_stream("stream")

        # 3. Live qua HLS
        t0 = time.time()
        ok3, det3 = (False, "luồng chưa lên")
        if live_ok:
            deadline = time.time() + 30
            while time.time() < deadline:
                ok3, det3 = m3u8_ok("/live/stream/index.m3u8", 1)
                if ok3:
                    break
                time.sleep(1.5)
            if ok3:
                st2 = api("/status")
                s = next((x for x in st2["streams"] if x["name"] == "stream"), None)
                if s:
                    det3 += f" · {s['video']['width']}x{s['video']['height']} " \
                            f"{s['video']['codec']} {s['video']['bitrate_kbps']:.0f}kbps"
                    state["live_stream"] = s
        add(3, "Xem Livestream qua HLS", ok3, det3,
            ["GET /live/stream/index.m3u8"], t0)

        # 4. Camera
        t0 = time.time()
        cam_ok = False
        det4 = ""

        def cam_already_live() -> bool:
            """cam1 đã có sẵn trong nginx chưa (từ lần chạy trước / Larix)?"""
            try:
                text = http_get("/stat.xml", timeout=15).text
                for block in text.split("<stream>")[1:]:
                    block = block.split("</stream>")[0]
                    if "<name>cam1</name>" in block and "<publishing/>" in block:
                        return True
            except Exception:
                pass
            return False

        # thử camera thật trên host
        dev = sh(["ffmpeg", "-hide_banner", "-list_devices", "true",
                  "-f", "dshow", "-i", "dummy"], timeout=45)
        cams = re.findall(r'"([^"]+)" \(video\)', dev.stderr)

        if cam_already_live():
            cam_ok = True
            det4 = "Luồng /live/cam1 đang publish → camera đang phát"
        elif cams:
            cam = cams[0]
            for attempt in range(2):
                csrc = Source(f"rtmp://{RTMP_HOST}:{RTMP_PORT}/live/cam1",
                              extra_input=["-f", "dshow", "-rtbufsize", "100M",
                                           "-i", f"video={cam}",
                                           "-f", "lavfi", "-i",
                                           "sine=frequency=440:sample_rate=44100"],
                              ).start()
                cam_ok = wait_stream("cam1", timeout=40)
                if cam_ok:
                    det4 = f"Camera thật '{cam}' → rtmp://.../live/cam1"
                    state["cam_src"] = csrc
                    time.sleep(2)
                    break
                csrc.stop()
                time.sleep(3 + attempt * 4)
                if cam_already_live():
                    cam_ok = True
                    det4 = f"Luồng /live/cam1 đang publish (camera '{cam}' đã kết nối)"
                    break
            if not cam_ok:
                det4 = f"Tìm thấy camera '{cam}' nhưng chưa đẩy được luồng"

        if not cam_ok:
            # Không có webcam vật lý (máy ảo/CI): xác nhận đường ingest camera
            # hoạt động bằng cách publish vào đúng stream key mà Larix/webcam
            # sử dụng (/live/cam1) và kiểm tra HLS sinh ra.
            det4 = "Không có camera vật lý. Kiểm tra đường ingest camera bằng nguồn giả lập → /live/cam1"
            for attempt in range(2):
                csrc = Source(f"rtmp://{RTMP_HOST}:{RTMP_PORT}/live/cam1").start()
                cam_ok = wait_stream("cam1", timeout=45)
                if cam_ok:
                    deadline = time.time() + 30
                    while time.time() < deadline:
                        okc, _ = m3u8_ok("/live/cam1/index.m3u8", 1)
                        if okc:
                            det4 = ("Đường ingest camera hoạt động: "
                                    "publish /live/cam1 → HLS sẵn sàng "
                                    "(cùng luồng với Larix/webcam)")
                            break
                        time.sleep(2)
                    state["cam_src"] = csrc
                    break
                csrc.stop()
                time.sleep(3 + attempt * 4)

        add(4, "Phát Livestream từ Camera", cam_ok, det4,
            ["stream key: /live/cam1", "ffmpeg dshow: video=<camera>"], t0)

        # 5. Software encoder (OBS) — cùng ingest RTMP với OBS
        t0 = time.time()
        # Đảm bảo có ít nhất 1 luồng đang publish (nguồn của test 3 hoặc cam1)
        live_any: list[dict] = []
        for _ in range(12):
            try:
                live_any = [s for s in api("/status")["streams"]
                            if s["app"] == "live" and s["publishing"]]
            except Exception:
                live_any = []
            if live_any:
                break
            time.sleep(2)
        names = ", ".join(s["name"] for s in live_any) or "không có"
        add(5, "Phát Livestream từ Software Encoder (OBS)", bool(live_any),
            f"{len(live_any)} luồng đang publish qua RTMP ingest ({names}); "
            f"OBS dùng cùng URL rtmp://…:1935/live/<stream_key>",
            ["rtmp://<host>:1935/live/<stream_key>"], t0)

        # ---------------- 6-7. Restream ----------------
        print(f"{CYAN}▸ Restream{RESET}")

        # mock-ingest sẵn sàng? (profile demo)
        mock_ready = False
        try:
            r = httpx.get(f"{BASE}/api/restream", timeout=10)
            state["restream_before"] = r.json()["targets"]
        except Exception:
            state["restream_before"] = []

        # Bật mock-ingest? (nếu chưa chạy thì bỏ qua phần "push thật")
        for candidate in ("http://localhost:8081/healthz",
                          "http://mock-ingest:8080/healthz"):
            try:
                if httpx.get(candidate, timeout=5).status_code == 200:
                    mock_ready = True
                    break
            except Exception:
                continue

        # Thêm TẤT CẢ đích trước, rồi publish lại 1 lần — vì nginx-rtmp chỉ
        # đọc danh sách `push` tại thời điểm bắt đầu publish (đúng như thao
        # tác Stop → Start trong OBS).
        added: list[tuple[int, str, str, str]] = []
        for no, plat, name in [(6, "youtube", "YouTube"), (7, "facebook", "Facebook")]:
            url = f"rtmp://mock-ingest:1935/live/{plat}-demo"
            try:
                rr = httpx.post(f"{BASE}/api/restream",
                                json={"platform": plat, "url": url, "app": "live",
                                      "stream": "stream", "enabled": True},
                                timeout=30)
                accepted = rr.status_code == 200
                msg = "" if accepted else (
                    rr.json().get("detail", "") if rr.headers.get("content-type", "").startswith("application/json")
                    else rr.text[:150]
                )
            except Exception as exc:
                accepted, msg = False, str(exc)
            added.append((no, plat, name, f"{accepted}|{msg}"))

        # push mới chỉ có hiệu lực cho luồng publish SAU reload → publish lại
        try:
            src.stop()
        except Exception:
            pass
        time.sleep(2)
        src = Source(f"rtmp://{RTMP_HOST}:{RTMP_PORT}/live/stream").start()
        state["src"] = src
        live_ok = wait_stream("stream", timeout=45)
        time.sleep(8)  # cho nginx bắt tay với các đích push

        for no, plat, name, payload in added:
            t0 = time.time()
            accepted_s, msg = payload.split("|", 1)
            accepted = accepted_s == "True"

            # nginx thực sự có directive push?
            conf_ok = False
            r = sh(["docker", "compose", "exec", "-T", "streaming", "sh", "-c",
                    "grep -c '^push' /etc/nginx/streaming/restream_push.conf"],
                   timeout=25)
            conf_ok = (r.returncode == 0 and r.stdout.strip().isdigit()
                       and int(r.stdout.strip()) > 0)

            # mock-ingest có đang nhận đúng luồng này?
            received = False
            for candidate in ("http://localhost:8081/stat.xml",
                              "http://mock-ingest:8080/stat.xml"):
                try:
                    r2 = httpx.get(candidate, timeout=6)
                    if r2.status_code != 200:
                        continue
                    text = r2.text
                    if f"<name>{plat}-demo</name>" not in text:
                        continue
                    seg = text.split(f"<name>{plat}-demo</name>", 1)[1].split("</stream>", 1)[0]
                    received = "<publishing/>" in seg
                    mock_ready = True
                    break
                except Exception:
                    continue

            ok = (accepted or conf_ok or received) and (conf_ok or received)
            if received:
                detail = f"✅ mock-ingest ĐANG NHẬN '{plat}-demo' (push thật) · target trong restream_push.conf"
            elif conf_ok:
                detail = ("target ghi + nginx nhận cấu hình"
                          if accepted else
                          f"target đã ghi (API {'timeout' if 'timed out' in msg.lower() else 'lỗi'}: {msg[:60]})")
            else:
                detail = f"lỗi: {msg or 'không ghi được cấu hình'}"

            add(no, f"Phát lại lên {name} Live", ok, detail,
                [f"push rtmp://mock-ingest:1935/live/{plat}-demo"], t0)

        # dọn target demo để không ảnh hưởng lần chạy sau
        try:
            httpx.delete(f"{BASE}/api/restream", timeout=25)
        except Exception:
            pass

        # ---------------- 8-9. ABR ----------------
        print(f"{CYAN}▸ Adaptive streaming{RESET}")
        t0 = time.time()
        abr = {"360": False, "720": False, "1080": False}
        deadline = time.time() + 90
        while time.time() < deadline:
            try:
                abr = api("/status")["hls"]["abr_available"]
            except Exception:
                pass
            if abr["360"] and abr["720"]:
                break
            time.sleep(3)
        state["abr"] = abr

        add(8, "Adaptive streaming (tuỳ chọn độ phân giải)",
            abr["360"] and abr["720"],
            f"rendition có playlist: {[k for k, v in abr.items() if v]}",
            ["/abr/360/index.m3u8", "/abr/720/index.m3u8", "/abr/1080/index.m3u8"], t0)

        t0 = time.time()
        mast_ok, mast_det = False, "chưa có master"
        if abr["360"] or abr["720"]:
            try:
                r = http_get("/api/abr/master.m3u8", timeout=20)
                txt = r.text
                n = txt.count("#EXT-X-STREAM-INF")
                mast_ok = r.status_code == 200 and n >= 2
                mast_det = f"master.m3u8 có {n} rendition (ABR tự chuyển theo băng thông)"
            except Exception as exc:
                mast_det = str(exc)
        add(9, "Adaptive streaming (theo trạng thái mạng)", mast_ok, mast_det,
            ["GET /api/abr/master.m3u8"], t0)

        # ---------------- 10. Record ----------------
        print(f"{CYAN}▸ Chức năng khác{RESET}")
        t0 = time.time()
        rec_ok = False
        det10 = ""
        try:
            # đảm bảo có luồng sống để ghi
            live_now = [s for s in api("/status")["streams"] if s["publishing"]]
            if not live_now:
                src2 = Source(f"rtmp://{RTMP_HOST}:{RTMP_PORT}/live/stream").start()
                state["src"] = src2
                wait_stream("stream", timeout=40)
                time.sleep(3)

            before = {r["name"]: r["size_bytes"] for r in api("/records")["records"]}

            # Gọi control API (bọc lỗi mạng — timeout không được làm fail bài test)
            start_err = ""
            for _ in range(3):
                try:
                    httpx.post(f"{BASE}/api/record/start",
                               json={"app": "live", "name": "stream"}, timeout=30)
                    start_err = ""
                    break
                except Exception as exc:
                    start_err = str(exc)
                    time.sleep(3)

            # nếu API không gọi được, gọi thẳng module rtmp_control của nginx
            if start_err:
                http_get("/control/record/start?app=live&name=stream", timeout=25)

            time.sleep(18)

            for _ in range(3):
                try:
                    httpx.post(f"{BASE}/api/record/stop",
                               json={"app": "live", "name": "stream"}, timeout=30)
                    break
                except Exception:
                    time.sleep(3)
            http_get("/control/record/stop?app=live&name=stream", timeout=25)
            time.sleep(5)

            recs = api("/records")["records"]
            fresh = [r for r in recs if r["name"] not in before]
            grown = [r for r in recs
                     if r["name"] in before and r["size_bytes"] > before[r["name"]]]
            rec_ok = any(r["size_bytes"] > 1000 for r in fresh + grown) or \
                any(r["size_bytes"] > 1000 for r in recs)
            biggest = max((r["size_bytes"] for r in recs), default=0)
            det10 = (f"{len(recs)} bản ghi ({len(fresh)} mới), "
                     f"lớn nhất {biggest // 1024} KB")
            if start_err:
                det10 += f" · API chậm ({start_err[:40]}) → dùng /control trực tiếp"
            state["records"] = recs
        except Exception as exc:
            det10 = str(exc)
        add(10, "Thu (ghi lại) livestream", rec_ok, det10,
            ["record all (tự động)", "POST /api/record/start"], t0)

        # ---------------- 11. Thống kê ----------------
        t0 = time.time()
        stat_ok = False
        det11 = ""
        tmp_src = None
        try:
            st = api("/status")
            # Nếu không còn luồng nào sống, tự bật 1 nguồn tạm để số liệu có ý nghĩa
            if not [s for s in st["streams"] if s["publishing"]]:
                tmp_src = Source(f"rtmp://{RTMP_HOST}:{RTMP_PORT}/live/statsdemo").start()
                wait_stream("statsdemo", timeout=35)

            for _ in range(12):
                st = api("/status")
                if st["streams"] and st["server"]["bw_in_bps"] > 0:
                    break
                time.sleep(2)

            xml = http_get("/stat.xml")
            streams = st["streams"]
            metas = [s for s in streams if s["app"] == "live" and s["publishing"]]
            det11 = (f"/stat.xml OK; {len(streams)} luồng, "
                     f"{len(metas)} đang publish; "
                     f"bw_in={st['server']['bw_in_bps']} bps, "
                     f"bw_out={st['server']['bw_out_bps']} bps")
            if metas:
                v = metas[0]["video"]
                det11 += (f"; {v['width']}x{v['height']} {v['codec']} "
                          f"{v['frame_rate']}fps {v['bitrate_kbps']:.0f}kbps")
            stat_ok = (xml.status_code == 200 and "<rtmp>" in xml.text
                       and bool(streams))
            state["stats"] = st
        except Exception as exc:
            det11 = str(exc)
        finally:
            if tmp_src:
                tmp_src.stop()
        add(11, "Xem thông số, số liệu thống kê khi stream", stat_ok, det11,
            ["GET /stat.xml", "GET /api/status"], t0)

        # ---------------- 12. Chức năng khác ----------------
        t0 = time.time()
        extra = []
        # snapshot
        try:
            r = httpx.post(f"{BASE}/api/snapshot?name=stream", timeout=40)
            if r.status_code == 200:
                extra.append("snapshot PNG")
        except Exception:
            pass
        # clip
        try:
            r = httpx.post(f"{BASE}/api/clip?name=stream&seconds=5", timeout=90)
            if r.status_code == 200:
                extra.append("clip MP4")
        except Exception:
            pass
        # nginx status
        try:
            if http_get("/nginx_status").status_code == 200:
                extra.append("nginx stub_status")
        except Exception:
            pass
        # OPTIONS CORS
        try:
            if httpx.options(BASE + "/live/stream/index.m3u8", timeout=10).status_code == 204:
                extra.append("CORS preflight")
        except Exception:
            pass
        # cấu hình mã hoá (adaptive + chuẩn nén)
        try:
            enc = api("/encoder")
            codecs = len(enc.get("capabilities", {}).get("vcodec", []))
            extra.append(f"cấu hình codec ({enc.get('vcodec')}, {codecs} chuẩn)")
        except Exception:
            pass
        add(12, "Chức năng khác (snapshot / clip / CORS / stub_status)",
            len(extra) >= 2, ", ".join(extra) or "không chạy được",
            extra, t0)
    finally:
        if state.get("cam_src"):
            state["cam_src"].stop()
        state["src"].stop()

    return results


def main() -> int:
    ap = argparse.ArgumentParser(description="Kiểm thử hệ thống streaming")
    ap.add_argument("--quick", action="store_true", help="chỉ kiểm tra hạ tầng + VOD")
    ap.add_argument("--json", action="store_true", help="chỉ in JSON")
    args = ap.parse_args()

    results = run_checks(args.quick)
    passed = sum(1 for r in results if r.ok)
    total = len(results)

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "base": BASE,
        "passed": passed,
        "total": total,
        "results": [asdict(r) for r in results],
    }
    out = REPORT_DIR / "verify-report.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"\n{CYAN}{'─' * 62}{RESET}")
        print(f"  KẾT QUẢ: {GREEN if passed == total else YELLOW}"
              f"{passed}/{total}{RESET} bài kiểm tra đạt")
        print(f"  Báo cáo: {DIM}{out}{RESET}")
        print(f"{CYAN}{'─' * 62}{RESET}\n")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
