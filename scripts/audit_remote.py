#!/usr/bin/env python3
"""
audit_remote.py — Kiểm tra một streaming server bên ngoài theo 12 chức năng
của Project 3, phục vụ đối chiếu.

    py -3 scripts/audit_remote.py
    py -3 scripts/audit_remote.py --base https://host --user u --pass p

Kết quả ghi ra reports/audit-remote.json
"""
from __future__ import annotations

import argparse
import json
import ssl
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

AUTH_BASE = ('MediaBrowser Client="audit", Device="audit", '
             'DeviceId="project3-audit", Version="1.0.0"')


class Remote:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")
        self.token: str | None = None
        self.user_id: str = ""

    def call(self, path: str, method: str = "GET", body=None,
             timeout: int = 30) -> tuple[int, object]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json")
        auth = AUTH_BASE + (f', Token="{self.token}"' if self.token else "")
        req.add_header("Authorization", auth)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                raw = r.read()
                try:
                    return r.status, json.loads(raw)
                except Exception:
                    return r.status, raw[:300]
        except urllib.error.HTTPError as e:
            return e.code, e.read()[:300]
        except Exception as exc:  # noqa: BLE001
            return 0, str(exc)

    def login(self, user: str, password: str) -> bool:
        s, d = self.call("/Users/AuthenticateByName", "POST",
                         {"Username": user, "Pw": password})
        if isinstance(d, dict) and d.get("AccessToken"):
            self.token = d["AccessToken"]
            self.user_id = (d.get("User") or {}).get("Id", "")
            return True
        return False


def probe_url(url: str, timeout: int = 15) -> object:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:  # noqa: BLE001
        return "no-connection"


def _raw_get(url: str, token: str | None) -> str:
    """Tải nội dung text đầy đủ (dùng cho playlist m3u8)."""
    req = urllib.request.Request(url, method="GET")
    req.add_header("Authorization",
                   AUTH_BASE + (f', Token="{token}"' if token else ""))
    try:
        with urllib.request.urlopen(req, timeout=40, context=CTX) as r:
            return r.read().decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return ""


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit remote streaming server")
    ap.add_argument("--base", default="https://henrydebserver.duckdns.org")
    ap.add_argument("--user", default="user")
    ap.add_argument("--pass", dest="password", default="user1234")
    ap.add_argument("--no-password", action="store_true",
                    help="dùng mật khẩu rỗng (tài khoản guest)")
    args = ap.parse_args()

    password = "" if args.no_password else args.password

    r = Remote(args.base)
    out: dict[str, object] = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "base": args.base,
        "checks": {},
    }

    print(f"\n═══ AUDIT: {args.base} ═══\n")

    # ---- nhận diện sản phẩm ----
    s, info = r.call("/System/Info/Public")
    product = info.get("ProductName") if isinstance(info, dict) else None
    print(f"▸ Sản phẩm       : {product} {info.get('Version') if isinstance(info, dict) else ''}")
    print(f"▸ ServerName     : {info.get('ServerName') if isinstance(info, dict) else '?'}")
    out["checks"]["product"] = product
    out["checks"]["version"] = info.get("Version") if isinstance(info, dict) else None

    # ---- endpoint hạ tầng nginx-rtmp ----
    print("\n▸ Endpoint hạ tầng RTMP/HLS của lab")
    infra = {}
    for p in ("/stat", "/stat.xml", "/control", "/nginx_status",
              "/live/stream/index.m3u8", "/hls/stream.m3u8",
              "/abr/master.m3u8", "/vod/index.m3u8"):
        code = probe_url(args.base + p)
        infra[p] = code
        print(f"    {p:28} → {code}")
    rtmp = probe_url(args.base.replace("https://", "http://") + ":1935/")
    infra["rtmp:1935"] = rtmp
    print(f"    {'rtmp://…:1935':28} → {rtmp}")
    out["checks"]["infra"] = infra

    # ---- đăng nhập ----
    print("\n▸ Đăng nhập")
    if not r.login(args.user, password):
        print("    ❌ không đăng nhập được")
        out["checks"]["logged_in"] = False
    else:
        print(f"    ✅ OK ({args.user})")
        out["checks"]["logged_in"] = True

        # ---- live tv ----
        print("\n▸ Live TV / ingest")
        s, lt = r.call("/LiveTv/Info")
        tuners = 0
        if isinstance(lt, dict):
            for sv in lt.get("Services") or []:
                tuners += len(sv.get("Tuners") or [])
        s, lcfg = r.call("/System/Configuration/livetv")
        hosts = (lcfg.get("TunerHosts") or []) if isinstance(lcfg, dict) else []
        print(f"    tuners={tuners}  TunerHosts={len(hosts)}")
        for h in hosts:
            print(f"      type={h.get('Type')} url={h.get('Url')}")
        out["checks"]["tuners"] = tuners
        out["checks"]["tuner_hosts"] = [
            {"type": h.get("Type"), "url": h.get("Url")} for h in hosts
        ]

        s, ch = r.call("/LiveTv/Channels?Recursive=true&Limit=20")
        items = ch.get("Items", []) if isinstance(ch, dict) else []
        print(f"    channels={len(items)}")
        playable = []
        for c in items[:5]:
            cid = c.get("Id")
            s, pi = r.call(f"/Items/{cid}/PlaybackInfo")
            path = None
            if isinstance(pi, dict):
                mss = pi.get("MediaSources") or []
                if mss:
                    path = mss[0].get("Path")
            s2, _ = r.call(f"/Videos/{cid}/master.m3u8")
            s3, _ = r.call(f"/Videos/{cid}/stream.ts")
            print(f"      • {c.get('Name')!r:26} src={path} "
                  f"master.m3u8={s2} stream.ts={s3}")
            playable.append({"name": c.get("Name"), "source": path,
                             "master_m3u8": s2, "stream_ts": s3})
        out["checks"]["channels"] = playable

        # ---- record ----
        print("\n▸ Record")
        recpath = lcfg.get("RecordingPath") if isinstance(lcfg, dict) else None
        s, recs = r.call("/LiveTv/Recordings?Limit=10")
        nrec = len(recs.get("Items", [])) if isinstance(recs, dict) else "?"
        s2, timers = r.call("/LiveTv/Timers")
        ntim = len(timers.get("Items", [])) if isinstance(timers, dict) else "?"
        print(f"    RecordingPath={recpath}  recordings={nrec}  timers={ntim}")
        out["checks"]["record"] = {
            "path": recpath, "recordings": nrec, "timers": ntim,
        }

        # ---- transcode ----
        print("\n▸ Transcode")
        s, enc = r.call("/System/Configuration/encoding")
        if isinstance(enc, dict):
            print(f"    HardwareAccelerationType={enc.get('HardwareAccelerationType')} "
                  f"EnableHW={enc.get('EnableHardwareEncoding')}")
            out["checks"]["transcode"] = {
                "hw": enc.get("HardwareAccelerationType"),
                "enabled": enc.get("EnableHardwareEncoding"),
            }

        # ---- library ----
        print("\n▸ Thư viện VOD")
        lib = {}
        for itype in ("Movie", "Episode", "Video"):
            s, res = r.call(
                f"/Items?Recursive=true&IncludeItemTypes={itype}&Limit=5")
            total = res.get("TotalRecordCount") if isinstance(res, dict) else "?"
            lib[itype] = total
            print(f"    {itype:9} total={total}")
        out["checks"]["library"] = lib

        # ---- ABR ladder trên VOD ----
        print("\n▸ ABR ladder (master playlist của 1 VOD)")
        ladder = {}
        s, res = r.call("/Items?Recursive=true&IncludeItemTypes=Movie&Limit=1")
        if isinstance(res, dict) and res.get("Items"):
            iid = res["Items"][0]["Id"]
            s, pi = r.call(f"/Items/{iid}/PlaybackInfo?UserId={r.user_id}")
            msid = ""
            if isinstance(pi, dict) and pi.get("MediaSources"):
                msid = pi["MediaSources"][0].get("Id") or ""
            q = (f"?MediaSourceId={msid}&VideoCodec=h264&AudioCodec=aac"
                 "&SegmentContainer=ts&MinSegments=1&BreakOnNonKeyFrames=true")
            s, txt = r.call(f"/Videos/{iid}/master.m3u8{q}")
            if isinstance(txt, bytes):
                txt = txt.decode("utf-8", "replace")
            body = txt if isinstance(txt, str) else ""
            n = body.count("#EXT-X-STREAM-INF")
            # body có thể bị cắt 300 byte → không đủ để đếm; thử lấy lại bản đầy đủ
            if n == 0 and s == 200:
                body = _raw_get(BASE + f"/Videos/{iid}/master.m3u8{q}", r.token)
                n = body.count("#EXT-X-STREAM-INF")
            ladder = {"status": s, "renditions": n,
                      "has_ladder": n >= 2,
                      "first_line": (body.splitlines()[1] if n and
                                     len(body.splitlines()) > 1 else "")}
            print(f"    master.m3u8 → {s} · {n} rendition "
                  f"⇒ {'CÓ' if n >= 2 else 'KHÔNG có'} ABR ladder")
        out["checks"]["abr_ladder"] = ladder

    REPORTS.mkdir(parents=True, exist_ok=True)
    p = REPORTS / "audit-remote.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n📄 Đã ghi {p}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
