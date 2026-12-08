#!/usr/bin/env python3
"""
Control-plane API cho hệ thống streaming (Project 3).

Chạy trong container `control-api`, được nginx proxy tại /api/.
Đọc trạng thái trực tiếp từ nginx-rtmp qua endpoint /stat.xml,
và điều khiển bằng module rtmp_control (/control/...).
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

NGINX_STAT = os.getenv("NGINX_STAT_URL", "http://127.0.0.1/stat.xml")
NGINX_CONTROL = os.getenv("NGINX_CONTROL_BASE", "http://127.0.0.1/control")
VOD_DIR = Path(os.getenv("VOD_DIR", "/var/media/vod"))
VOD_HLS_DIR = Path(os.getenv("VOD_HLS_DIR", "/var/hls/vod"))
MEDIA_DIR = Path(os.getenv("MEDIA_DIR", "/var/media"))
RECORDS_DIR = Path(os.getenv("RECORDS_DIR", "/var/media/records"))
RESTREAM_CONF = Path(os.getenv("RESTREAM_CONF", "/etc/nginx/streaming/restream_push.conf"))
ENCODER_CONF = Path(os.getenv("ENCODER_CONF", "/etc/nginx/streaming/encoder.conf"))
CLIPS_DIR = Path(os.getenv("CLIPS_DIR", "/var/media/clips"))
SNAPSHOTS_DIR = Path(os.getenv("SNAPSHOT_DIR", "/var/media/snapshots"))

# Giới hạn lưu trữ bản ghi: `record all` ghi MỌI luồng nên rất dễ đầy đĩa.
# SIGBUS của containerd có thể xảy ra khi ổ ảo hết chỗ ⇒ phải tự dọn.
RECORD_KEEP_FILES = int(os.getenv("RECORD_KEEP_FILES", "20"))
RECORD_MAX_TOTAL_MB = int(os.getenv("RECORD_MAX_TOTAL_MB", "2048"))


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """Dọn bản ghi cũ ngay khi service khởi động."""
    try:
        res = _prune_records()
        print(f"[records] prune lúc khởi động: {res}")
    except Exception as exc:  # noqa: BLE001
        print(f"[records] prune lỗi: {exc}")
    yield


app = FastAPI(
    title="Streaming Control API",
    version="1.0.0",
    description="API điều khiển & thống kê cho hệ thống streaming nginx-rtmp",
    lifespan=_lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------------
#  Helpers
# --------------------------------------------------------------------------
def _http() -> httpx.Client:
    return httpx.Client(timeout=5.0)


def _control(cmd: str, params: str = "") -> dict[str, Any]:
    """Gọi module rtmp_control của nginx."""
    url = f"{NGINX_CONTROL}/{cmd}" + (f"?{params}" if params else "")
    try:
        with _http() as c:
            r = c.get(url)
        return {"ok": r.status_code < 300, "status": r.status_code, "body": r.text.strip()}
    except Exception as exc:  # pragma: no cover
        return {"ok": False, "error": str(exc)}


def _fetch_stat_xml() -> ET.Element:
    try:
        with _http() as c:
            r = c.get(NGINX_STAT)
            r.raise_for_status()
            return ET.fromstring(r.content)
    except Exception as exc:
        raise HTTPException(503, f"Không đọc được /stat.xml: {exc}") from exc


def _txt(el: ET.Element | None, tag: str, default: str = "") -> str:
    if el is None:
        return default
    found = el.find(tag)
    return (found.text or default) if found is not None else default


def _num(el: ET.Element | None, tag: str) -> int:
    try:
        return int(_txt(el, tag, "0"))
    except (TypeError, ValueError):
        return 0


def _parse_stats() -> dict[str, Any]:
    root = _fetch_stat_xml()
    nginx_ver = _txt(root, "nginx_version")

    server = {
        "uptime_ms": _num(root, "uptime"),
        "bw_in_bps": _num(root, "bw_in"),
        "bw_out_bps": _num(root, "bw_out"),
        "bytes_in": _num(root, "bytes_in"),
        "bytes_out": _num(root, "bytes_out"),
        "connections_total": _num(root, "nclients"),
    }

    applications: list[dict[str, Any]] = []
    streams: list[dict[str, Any]] = []

    # QUAN TRỌNG: <application> nằm trong <server>, không phải con trực tiếp
    # của <rtmp>. Dùng iter để chắc chắn bắt được mọi cấp lồng nhau.
    for app_el in root.iter("application"):
        app_name = _txt(app_el, "name")
        live_el = app_el.find("live")
        app_info: dict[str, Any] = {
            "name": app_name,
            "live": live_el is not None,
            "clients_total": 0,
            "streams": [],
        }
        if live_el is None:
            applications.append(app_info)
            continue

        for st in live_el.findall("stream"):
            name_el = st.find("name")
            stream_name = (name_el.text or "") if name_el is not None else ""
            meta = st.find("meta")
            video = meta.find("video") if meta is not None else None
            audio = meta.find("audio") if meta is not None else None

            publishing = st.find("publishing") is not None
            active = st.find("active") is not None

            # nginx-rtmp KHÔNG điền <bps> trong <meta>; đo từ bw_video/bw_audio
            bw_video = _num(st, "bw_video")
            bw_audio = _num(st, "bw_audio")
            bw_in = _num(st, "bw_in")

            info = {
                "app": app_name,
                "name": stream_name,
                "publishing": publishing,
                "active": active,
                "nclients": _num(st, "nclients"),
                "bw_in_bps": bw_in,
                "bw_out_bps": _num(st, "bw_out"),
                "bytes_in": _num(st, "bytes_in"),
                "bytes_out": _num(st, "bytes_out"),
                "time_ms": _num(st, "time"),
                "video": {
                    "codec": _txt(video, "codec"),
                    "width": _num(video, "width"),
                    "height": _num(video, "height"),
                    "frame_rate": _num(video, "frame_rate"),
                    "bitrate_kbps": round(bw_video / 1000.0, 1),
                },
                "audio": {
                    "codec": _txt(audio, "codec"),
                    "sample_rate": _num(audio, "sample_rate"),
                    "channels": _num(audio, "channels"),
                    "bitrate_kbps": round(bw_audio / 1000.0, 1),
                },
            }
            app_info["streams"].append(info)
            app_info["clients_total"] += info["nclients"]
            streams.append(info)

        applications.append(app_info)

    return {
        "nginx_version": nginx_ver,
        "server": server,
        "applications": applications,
        "streams": streams,
        "timestamp": time.time(),
    }


def _safe_name(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.\-]{1,64}", name or ""):
        raise HTTPException(400, "Tên chỉ gồm chữ, số, _ . - (tối đa 64 ký tự)")
    return name


def _run_ffmpeg(args: list[str], timeout: int = 1800) -> subprocess.Popen:
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# --------------------------------------------------------------------------
#  Models
# --------------------------------------------------------------------------
class RestreamTarget(BaseModel):
    platform: str = Field(..., description="youtube | facebook | custom")
    url: str = Field(..., description="rtmp(s)://... URL đích (kèm stream key)")
    app: str = Field("live", description="Ứng dụng nguồn")
    stream: str = Field("stream", description="Tên luồng nguồn")
    enabled: bool = True


class RecordRequest(BaseModel):
    app: str = "live"
    name: str = "stream"


class VodConvertRequest(BaseModel):
    filename: str
    renditions: list[str] = Field(default_factory=lambda: ["source"])
    segment_time: int = 6


class LadderEntry(BaseModel):
    height: int = Field(..., ge=144, le=2160, description="chiều cao (pixel)")
    bitrate: str = Field("1500k", description="vd 1500k / 2M")
    maxrate: str = Field("1650k")
    bufsize: str = Field("3000k")
    audio_bitrate: str = Field("96k")


class EncoderConfig(BaseModel):
    vcodec: str = Field("libx264", description="libx264 | libx265 | libvpx-vp9 | libaom-av1")
    acodec: str = Field("aac", description="aac | libmp3lame | libopus | copy")
    preset: str = Field("ultrafast", description="ultrafast | superfast | veryfast | fast")
    profile: str = Field("main", description="baseline | main | high (chỉ H.264)")
    tune: str = Field("zerolatency")
    segment_type: str = Field("mpegts", description="mpegts | fmp4")
    gop: int = Field(60, ge=10, le=300)
    ladder: list[LadderEntry] = Field(
        default_factory=lambda: [
            LadderEntry(height=1080, bitrate="3000k", maxrate="3300k",
                        bufsize="6000k", audio_bitrate="128k"),
            LadderEntry(height=720, bitrate="1500k", maxrate="1650k",
                        bufsize="3000k", audio_bitrate="96k"),
            LadderEntry(height=360, bitrate="600k", maxrate="660k",
                        bufsize="1200k", audio_bitrate="64k"),
        ]
    )


# --------------------------------------------------------------------------
#  Endpoints
# --------------------------------------------------------------------------
@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "control-api", "time": time.time()}


@app.get("/status")
def status() -> dict[str, Any]:
    """Toàn bộ trạng thái server + danh sách luồng đang live."""
    data = _parse_stats()
    abr = _abr_ready()
    _sync_abr_master(abr)
    data["hls"] = {
        "live": "/live/<stream>/index.m3u8",
        "abr_master": "/abr/master.m3u8",
        "vod": "/vod/index.m3u8",
        "abr_available": abr,
    }
    data["files"] = {
        "vod": _list_vod(),
        "records": _list_records(),
    }
    return data


def _abr_ready() -> dict[str, bool]:
    """Kiểm tra rendition nào (theo chiều cao trong ladder) đã có playlist."""
    base = VOD_HLS_DIR.parent / "abr"
    ladder = _read_encoder().get("ladder") or []
    return {str(e["height"]): (base / str(e["height"]) / "index.m3u8").exists()
            for e in ladder}


MASTER_PATH = None  # gán trong _sync_abr_master

# Bảng quy đổi bitrate → BANDWIDTH (bps) cho master playlist
def _parse_rate(v: str) -> int:
    v = str(v).strip().lower()
    num = re.sub(r"[^\d.]", "", v) or "0"
    try:
        n = float(num)
    except ValueError:
        return 0
    if v.endswith("m"):
        return int(n * 1_000_000)
    if v.endswith("k"):
        return int(n * 1_000)
    return int(n)


CODECS_ATTR = {
    "libx264": 'avc1.4d401f,mp4a.40.2',
    "libx265": 'hvc1.1.6.L93.B0,mp4a.40.2',
    "libvpx-vp9": 'vp09.00.10.08,mp4a.40.2',
    "libaom-av1": 'av01.0.04M.08,mp4a.40.2',
}


def _sync_abr_master(abr: dict[str, bool]) -> None:
    """Ghi lại /var/hls/abr/master.m3u8 theo cấu hình encoder hiện hành.

    Master chỉ liệt kê rendition nào đã thật sự có playlist ⇒ player không
    bao giờ gặp 404 khi 1 rendition chưa kịp sinh.
    """
    global MASTER_PATH
    master = VOD_HLS_DIR.parent / "abr" / "master.m3u8"
    MASTER_PATH = master

    cfg = _read_encoder()
    codecs = CODECS_ATTR.get(cfg.get("vcodec", "libx264"), CODECS_ATTR["libx264"])
    segment_type = cfg.get("segment_type", "mpegts")

    lines = ["#EXTM3U", "#EXT-X-VERSION:3"]
    count = 0
    for e in cfg.get("ladder") or []:
        h = str(e["height"])
        if not abr.get(h):
            continue
        bw = _parse_rate(e.get("bitrate", "1500k"))
        # chiều rộng suy ra theo tỉ lệ 16:9, làm tròn số chẵn
        w = int(round(int(h) * 16 / 9 / 2)) * 2
        lines.append(
            f'#EXT-X-STREAM-INF:BANDWIDTH={bw},RESOLUTION={w}x{h},CODECS="{codecs}"'
        )
        lines.append(f"/abr/{h}/index.m3u8")
        count += 1

    content = "\n".join(lines) + "\n"
    try:
        if not master.exists() or master.read_text(encoding="utf-8") != content:
            master.parent.mkdir(parents=True, exist_ok=True)
            master.write_text(content, encoding="utf-8")
    except OSError:
        pass


@app.get("/streams")
def list_streams() -> dict[str, Any]:
    """Chỉ danh sách luồng (gọn)."""
    data = _parse_stats()
    return {
        "count": len(data["streams"]),
        "streams": data["streams"],
        "server": data["server"],
    }


@app.get("/vod")
def list_vod() -> dict[str, Any]:
    return {"files": _list_vod()}


def _list_vod() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not VOD_DIR.exists():
        return out
    for p in sorted(VOD_DIR.iterdir()):
        if p.is_file() and p.suffix.lower() in {".mp4", ".flv", ".mkv", ".mov", ".ts"}:
            out.append(
                {
                    "name": p.name,
                    "size_bytes": p.stat().st_size,
                    "rtmp": f"rtmp://<host>:1935/vod/{p.name}",
                    "http": f"/media/vod/{p.name}",
                    "hls": f"/vod/{p.stem}/index.m3u8"
                    if (VOD_HLS_DIR / p.stem / "index.m3u8").exists()
                    else None,
                }
            )
    return out


def _list_records() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not RECORDS_DIR.exists():
        return out
    for p in sorted(RECORDS_DIR.iterdir()):
        if p.is_file():
            out.append(
                {
                    "name": p.name,
                    "size_bytes": p.stat().st_size,
                    "mtime": p.stat().st_mtime,
                    "url": f"/records/{p.name}",
                }
            )
    return out


def _prune_records(keep_files: int | None = None,
                   max_total_mb: int | None = None) -> dict[str, Any]:
    """Xoá bản ghi cũ để không làm đầy ổ đĩa.

    Giữ tối đa `keep_files` file mới nhất và tổng dung lượng <= `max_total_mb`.
    """
    keep = RECORD_KEEP_FILES if keep_files is None else max(1, keep_files)
    max_mb = RECORD_MAX_TOTAL_MB if max_total_mb is None else max(1, max_total_mb)
    if not RECORDS_DIR.exists():
        return {"deleted": 0, "freed_bytes": 0}

    files = sorted(
        (p for p in RECORDS_DIR.iterdir() if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,          # mới nhất trước
    )
    deleted, freed = 0, 0
    total = 0
    for idx, p in enumerate(files):
        size = p.stat().st_size
        over_count = idx >= keep
        over_size = (total + size) > max_mb * 1024 * 1024
        if over_count or over_size:
            try:
                p.unlink()
                deleted += 1
                freed += size
                continue
            except OSError:
                pass
        total += size
    return {"deleted": deleted, "freed_bytes": freed,
            "kept": len(files) - deleted, "total_bytes": total}


@app.get("/records")
def list_records() -> dict[str, Any]:
    return {"records": _list_records()}


@app.post("/records/prune")
def prune_records(keep: int | None = Query(None, ge=1, le=500),
                  max_mb: int | None = Query(None, ge=16, le=200_000)) -> dict[str, Any]:
    """Dọn bản ghi cũ (mặc định giữ 20 file / tối đa 2 GB)."""
    res = _prune_records(keep, max_mb)
    return {"ok": True, **res, "records": _list_records()}


# ---------------------------- Record --------------------------------------
@app.post("/record/start")
def record_start(req: RecordRequest) -> dict[str, Any]:
    _safe_name(req.app)
    _safe_name(req.name)
    # dọn bản ghi cũ trước khi tạo file mới (tránh đầy ổ)
    pruned = _prune_records()
    res = _control("record/start", f"app={req.app}&name={req.name}")
    return {"action": "record_start", "request": req.model_dump(),
            "pruned": pruned, "result": res}


@app.post("/record/stop")
def record_stop(req: RecordRequest) -> dict[str, Any]:
    _safe_name(req.app)
    _safe_name(req.name)
    res = _control("record/stop", f"app={req.app}&name={req.name}")
    return {"action": "record_stop", "request": req.model_dump(), "result": res}


# ---------------------------- Restream ------------------------------------
def _read_restream() -> list[dict[str, Any]]:
    if not RESTREAM_CONF.exists():
        return []
    text = RESTREAM_CONF.read_text(encoding="utf-8", errors="ignore")
    targets: list[dict[str, Any]] = []
    for m in re.finditer(r"push\s+(\S+?);\s*#\s*(.+)$", text, re.M):
        label = m.group(2).strip()
        platform = label.split(":", 1)[0] if ":" in label else label
        targets.append(
            {"platform": platform, "url": m.group(1), "label": label, "enabled": True}
        )
    return targets


def _write_restream(targets: list[dict[str, Any]]) -> None:
    RESTREAM_CONF.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Tự sinh bởi control-api — ĐỪNG sửa tay khi server đang chạy."]
    for t in targets:
        if t.get("enabled", True):
            label = re.sub(r"[\r\n#]", " ", str(t.get("label") or t.get("platform") or "restream"))
            lines.append(f"push {t['url']}; # {label}")
    lines.append("")
    RESTREAM_CONF.write_text("\n".join(lines), encoding="utf-8")


def _nginx_ok() -> bool:
    """Chạy `nginx -t` để chắc cấu hình (kể cả DNS push) hợp lệ."""
    try:
        r = subprocess.run(
            ["/usr/local/nginx/sbin/nginx", "-t"],
            capture_output=True, text=True, timeout=20,
        )
        return r.returncode == 0
    except Exception:
        return False


def _apply_restream(targets: list[dict[str, Any]]) -> tuple[bool, str]:
    """Ghi cấu hình restream rồi yêu cầu container nginx reload.

    control-api KHÔNG có binary nginx; việc `nginx -t` + reload do watcher
    trong container streaming thực hiện. Watcher ghi kết quả vào
    reload.status; API đọc lại để biết thành công/thất bại và báo cho UI.
    """
    trigger = RESTREAM_CONF.parent / "reload.trigger"
    status = RESTREAM_CONF.parent / "reload.status"
    previous = RESTREAM_CONF.read_text(encoding="utf-8") if RESTREAM_CONF.exists() else ""

    _write_restream(targets)

    try:
        status.write_text("pending", encoding="utf-8")
        now = time.time()
        trigger.touch()
        os.utime(trigger, (now, now))
    except OSError as exc:
        RESTREAM_CONF.write_text(previous, encoding="utf-8")
        return False, f"Không ghi được trigger reload: {exc}"

    # chờ watcher xử lý (tối đa ~12s)
    result = "timeout"
    for _ in range(24):
        time.sleep(0.5)
        try:
            result = status.read_text(encoding="utf-8").strip()
        except OSError:
            result = "timeout"
        if result in {"ok", "invalid", "reload_failed"}:
            break

    if result == "ok":
        return True, "Đã cập nhật restream và reload nginx"
    if result == "invalid":
        RESTREAM_CONF.write_text(previous, encoding="utf-8")
        return False, (
            "URL đích không hợp lệ hoặc host không phân giải được — đã hoàn tác"
        )
    if result == "reload_failed":
        RESTREAM_CONF.write_text(previous, encoding="utf-8")
        return False, "nginx reload thất bại — đã hoàn tác"
    return False, "Hết thời gian chờ nginx reload (watcher không phản hồi)"


@app.get("/restream")
def restream_list() -> dict[str, Any]:
    return {"targets": _read_restream(), "file": str(RESTREAM_CONF)}


@app.post("/restream")
def restream_add(t: RestreamTarget) -> dict[str, Any]:
    if not re.match(r"^rtmps?://", t.url):
        raise HTTPException(400, "URL phải bắt đầu bằng rtmp:// hoặc rtmps://")
    targets = _read_restream()
    targets.append(
        {
            "platform": t.platform,
            "url": t.url,
            "label": f"{t.platform}:{t.stream}",
            "enabled": t.enabled,
        }
    )
    ok, msg = _apply_restream(targets)
    if not ok:
        raise HTTPException(400, msg)
    return {"ok": True, "message": msg, "targets": _read_restream()}


@app.delete("/restream")
def restream_clear() -> dict[str, Any]:
    ok, msg = _apply_restream([])
    if not ok:
        raise HTTPException(400, msg)
    return {"ok": True, "message": msg, "targets": []}


def _reload_nginx() -> bool:
    try:
        r = subprocess.run(
            ["/usr/local/nginx/sbin/nginx", "-s", "reload"],
            capture_output=True, text=True, timeout=15,
        )
        return r.returncode == 0
    except Exception:
        return False


# ---------------------------- HLS ABR master ------------------------------
# ---------------------------- Encoder config -----------------------------
ALLOWED_VCODEC = {"libx264", "libx265", "libvpx-vp9", "libaom-av1"}
ALLOWED_ACODEC = {"aac", "libmp3lame", "libopus", "copy"}
ALLOWED_PRESET = {"ultrafast", "superfast", "veryfast", "fast"}
ALLOWED_PROFILE = {"baseline", "main", "high"}
ALLOWED_SEGMENT = {"mpegts", "fmp4"}
FMP4_ONLY = {"libvpx-vp9", "libaom-av1", "libopus"}


def _read_encoder() -> dict[str, Any]:
    """Đọc encoder.conf (cú pháp KEY=value của shell)."""
    defaults: dict[str, Any] = {
        "vcodec": "libx264", "acodec": "aac", "preset": "ultrafast",
        "profile": "main", "tune": "zerolatency", "segment_type": "mpegts",
        "gop": 60,
        "ladder": [
            {"height": 1080, "bitrate": "3000k", "maxrate": "3300k",
             "bufsize": "6000k", "audio_bitrate": "128k"},
            {"height": 720, "bitrate": "1500k", "maxrate": "1650k",
             "bufsize": "3000k", "audio_bitrate": "96k"},
            {"height": 360, "bitrate": "600k", "maxrate": "660k",
             "bufsize": "1200k", "audio_bitrate": "64k"},
        ],
    }
    if not ENCODER_CONF.exists():
        return defaults

    raw: dict[str, str] = {}
    for line in ENCODER_CONF.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        # file dùng KEY HOA (VCODEC=…) → chuẩn hoá về chữ HOA khi lưu
        raw[k.strip().upper()] = v.strip().strip('"').strip("'")

    out = dict(defaults)
    for key in ("vcodec", "acodec", "preset", "profile", "tune", "segment_type"):
        if key.upper() in raw:
            out[key] = raw[key.upper()]
    if "GOP" in raw:
        try:
            out["gop"] = int(raw["GOP"])
        except ValueError:
            pass

    ladder: list[dict[str, Any]] = []
    for entry in raw.get("LADDER", "").split():
        parts = entry.split(":")
        if len(parts) < 2:
            continue
        try:
            h = int(parts[0])
        except ValueError:
            continue
        ladder.append({
            "height": h,
            "bitrate": parts[1] if len(parts) > 1 else "1500k",
            "maxrate": parts[2] if len(parts) > 2 else "1650k",
            "bufsize": parts[3] if len(parts) > 3 else "3000k",
            "audio_bitrate": parts[4] if len(parts) > 4 else "96k",
        })
    if ladder:
        out["ladder"] = ladder
    return out


def _validate_encoder(c: EncoderConfig) -> str:
    """Trả chuỗi lỗi (rỗng = hợp lệ)."""
    if c.vcodec not in ALLOWED_VCODEC:
        return f"vcodec không hỗ trợ: {c.vcodec}"
    if c.acodec not in ALLOWED_ACODEC:
        return f"acodec không hỗ trợ: {c.acodec}"
    if c.preset not in ALLOWED_PRESET:
        return f"preset không hỗ trợ: {c.preset}"
    if c.profile not in ALLOWED_PROFILE:
        return f"profile không hỗ trợ: {c.profile}"
    if c.segment_type not in ALLOWED_SEGMENT:
        return f"segment_type không hỗ trợ: {c.segment_type}"
    if not 1 <= len(c.ladder) <= 4:
        return "ladder phải có từ 1 đến 4 mức chất lượng"
    heights = [e.height for e in c.ladder]
    if len(set(heights)) != len(heights):
        return "các mức chất lượng bị trùng chiều cao — ABR cần khác nhau"
    pat = re.compile(r"^\d+(\.\d+)?[kKmM]?$")
    for e in c.ladder:
        for field_name in ("bitrate", "maxrate", "bufsize", "audio_bitrate"):
            val = str(getattr(e, field_name))
            if not pat.fullmatch(val):
                return f"{field_name} không hợp lệ: {val} (vd 1500k, 2M)"
    # codec cần fMP4 thì tự nâng (không báo lỗi)
    return ""


def _write_encoder(c: EncoderConfig) -> None:
    seg = c.segment_type
    if c.vcodec in FMP4_ONLY or c.acodec in FMP4_ONLY:
        seg = "fmp4"
    ladder = " ".join(
        f"{e.height}:{e.bitrate}:{e.maxrate}:{e.bufsize}:{e.audio_bitrate}"
        for e in c.ladder
    )
    body = f"""# Tự sinh bởi control-api — chỉnh trên web, đừng sửa tay khi đang chạy.
VCODEC={c.vcodec}
ACODEC={c.acodec}
PRESET={c.preset}
PROFILE={c.profile}
TUNE={c.tune}
SEGMENT_TYPE={seg}
GOP={c.gop}
LADDER="{ladder}"
"""
    ENCODER_CONF.parent.mkdir(parents=True, exist_ok=True)
    ENCODER_CONF.write_text(body, encoding="utf-8")

    # Dọn TOÀN BỘ rendition để lần publish sau sinh lại từ đầu.
    # Nếu chỉ xoá mức không còn trong ladder, mức trùng tên sẽ giữ playlist
    # cũ (sai codec/độ phân giải) và người xem thấy nội dung lẫn lộn.
    abr_dir = VOD_HLS_DIR.parent / "abr"
    try:
        if abr_dir.is_dir():
            for child in abr_dir.iterdir():
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
            # master rỗng cho tới khi rendition mới xuất hiện
            (abr_dir / "master.m3u8").write_text(
                "#EXTM3U\n#EXT-X-VERSION:3\n", encoding="utf-8")
    except OSError:
        pass


@app.get("/encoder")
def encoder_get() -> dict[str, Any]:
    """Cấu hình mã hoá hiện hành + danh sách codec máy chủ hỗ trợ."""
    cfg = _read_encoder()
    cfg["capabilities"] = {
        "vcodec": ["libx264", "libx265", "libvpx-vp9", "libaom-av1"],
        "acodec": ["aac", "libmp3lame", "libopus", "copy"],
        "preset": ["ultrafast", "superfast", "veryfast", "fast"],
        "profile": ["baseline", "main", "high"],
        "segment_type": ["mpegts", "fmp4"],
        "max_renditions": 4,
    }
    cfg["vcodec_label"] = {
        "libx264": "H.264 / AVC",
        "libx265": "H.265 / HEVC",
        "libvpx-vp9": "VP9",
        "libaom-av1": "AV1",
    }.get(cfg["vcodec"], cfg["vcodec"])
    cfg["acodec_label"] = {
        "aac": "AAC",
        "libmp3lame": "MP3",
        "libopus": "Opus",
        "copy": "Giữ nguyên (copy)",
    }.get(cfg["acodec"], cfg["acodec"])
    cfg["file"] = str(ENCODER_CONF)
    return cfg


@app.put("/encoder")
def encoder_set(c: EncoderConfig) -> dict[str, Any]:
    """Lưu cấu hình mã hoá. Áp dụng cho lần publish TIẾP THEO."""
    err = _validate_encoder(c)
    if err:
        raise HTTPException(400, err)
    _write_encoder(c)
    cfg = _read_encoder()
    return {
        "ok": True,
        "message": "Đã lưu. Cấu hình mới áp dụng khi luồng được publish lại.",
        "config": cfg,
    }


@app.post("/encoder/reset")
def encoder_reset() -> dict[str, Any]:
    """Trả cấu hình về mặc định H.264/AAC, 3 mức 1080/720/360."""
    _write_encoder(EncoderConfig())
    return {"ok": True, "message": "Đã khôi phục mặc định",
            "config": _read_encoder()}


@app.get("/abr/master.m3u8")
def abr_master() -> HTMLResponse:
    """Sinh master playlist động từ các rendition đang có."""
    base = VOD_HLS_DIR.parent / "abr"
    _sync_abr_master(_abr_ready())
    master = base / "master.m3u8"
    if not master.exists():
        raise HTTPException(404, "Chưa có rendition ABR nào (chưa ai publish vào app abr)")
    return HTMLResponse(master.read_text(encoding="utf-8"),
                        media_type="application/vnd.apple.mpegurl")


# ---------------------------- VOD convert --------------------------------
@app.post("/vod/convert")
def vod_convert(req: VodConvertRequest) -> dict[str, Any]:
    src = VOD_DIR / req.filename
    if not src.exists():
        raise HTTPException(404, f"Không tìm thấy {src}")
    out_dir = VOD_HLS_DIR / src.stem
    out_dir.mkdir(parents=True, exist_ok=True)

    args = [
        "ffmpeg", "-hide_banner", "-loglevel", "warning", "-y",
        "-i", str(src),
        "-profile:v", "baseline", "-level", "3.0",
        "-start_number", "0",
        "-hls_time", str(req.segment_time),
        "-hls_list_size", "0",
        "-hls_segment_filename", str(out_dir / "seg_%05d.ts"),
        "-f", "hls", str(out_dir / "index.m3u8"),
    ]
    _run_ffmpeg(args)
    return {
        "ok": True,
        "job": "vod_convert",
        "output": f"/vod/{src.stem}/index.m3u8",
        "dir": str(out_dir),
    }


# ---------------------------- Snapshot -----------------------------------
@app.post("/snapshot")
def snapshot(name: str = Query("stream")) -> dict[str, Any]:
    """Chụp 1 khung hình từ luồng live đang chạy → PNG."""
    _safe_name(name)
    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    out = SNAPSHOTS_DIR / f"{name}_{int(time.time())}.png"
    src = f"rtmp://127.0.0.1:1935/live/{name}"
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", src,
         "-frames:v", "1", str(out)],
        capture_output=True, text=True, timeout=20,
    )
    if not out.exists():
        raise HTTPException(502, f"Không chụp được khung hình: {r.stderr[-300:]}")
    return {"ok": True, "file": out.name, "url": f"/media/snapshots/{out.name}"}


# ---------------------------- Clip ---------------------------------------
@app.post("/clip")
def clip(name: str = Query("stream"), seconds: int = Query(10, ge=2, le=300)) -> dict[str, Any]:
    """Cắt `seconds` giây từ luồng live → mp4."""
    _safe_name(name)
    CLIPS_DIR.mkdir(parents=True, exist_ok=True)
    out = CLIPS_DIR / f"{name}_{int(time.time())}.mp4"
    src = f"rtmp://127.0.0.1:1935/live/{name}"
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", src,
         "-t", str(seconds), "-c", "copy", str(out)],
        capture_output=True, text=True, timeout=seconds + 60,
    )
    if not out.exists():
        raise HTTPException(502, f"Không cắt được clip: {r.stderr[-300:]}")
    return {"ok": True, "file": out.name, "url": f"/media/clips/{out.name}"}


# ---------------------------- Drop client --------------------------------
@app.post("/drop")
def drop_client(app_name: str = Query("live"), name: str = Query("stream")) -> dict[str, Any]:
    _safe_name(app_name)
    _safe_name(name)
    return {"result": _control("drop", f"app={app_name}&name={name}")}


@app.get("/raw/stat")
def raw_stat() -> JSONResponse:
    """XML thô, tiện debug."""
    root = _fetch_stat_xml()
    return JSONResponse({"xml": ET.tostring(root, encoding="unicode")[:20000]})
