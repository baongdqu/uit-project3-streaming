#!/usr/bin/env python3
"""
build_report.py — Sinh báo cáo HTML hoàn chỉnh cho đồ án.

Kết hợp docs/BAO_CAO.md + docs/HUONG_DAN.md + kết quả verify.json
thành một trang HTML đẹp, tự chứa, mở được offline.

    py -3 scripts/build_report.py
    → docs/BAO_CAO.html
"""
from __future__ import annotations

import html
import json
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
REPORTS = ROOT / "reports"


# ---------------------------------------------------------------- markdown
def md_to_html(md: str) -> str:
    """Markdown → HTML tối giản nhưng đủ dùng (heading, code, table, list…)."""
    lines = md.split("\n")
    out: list[str] = []
    i = 0
    in_code = False
    code_buf: list[str] = []
    list_stack: list[str] = []

    def close_lists():
        while list_stack:
            out.append(f"</{list_stack.pop()}>")

    def inline(txt: str) -> str:
        txt = html.escape(txt)
        # code `x`
        txt = re.sub(r"`([^`]+)`", r"<code>\1</code>", txt)
        # bold
        txt = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", txt)
        # italic
        txt = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"<em>\1</em>", txt)
        # link [txt](url)
        txt = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', txt)
        # autolink <http://...>
        txt = re.sub(r"&lt;(https?://[^&]+)&gt;", r'<a href="\1">\1</a>', txt)
        return txt

    while i < len(lines):
        line = lines[i]

        # ---- code fence ----
        if line.strip().startswith("```"):
            if in_code:
                lang = code_buf[0] if code_buf and code_buf[0].strip() else ""
                body = "\n".join(code_buf[1:]) if lang else "\n".join(code_buf)
                out.append(
                    f'<pre class="code"><code>{html.escape(body)}</code></pre>'
                )
                code_buf, in_code = [], False
            else:
                close_lists()
                in_code = True
                code_buf = [line.strip()[3:]]
            i += 1
            continue

        if in_code:
            code_buf.append(line)
            i += 1
            continue

        # ---- table ----
        if line.strip().startswith("|") and i + 1 < len(lines) and \
           re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            close_lists()
            headers = [c.strip() for c in line.strip().strip("|").split("|")]
            out.append('<div class="table-wrap"><table class="md-table"><thead><tr>')
            for h in headers:
                out.append(f"<th>{inline(h)}</th>")
            out.append("</tr></thead><tbody>")
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in cells) + "</tr>")
                i += 1
            out.append("</tbody></table></div>")
            continue

        # ---- heading ----
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            close_lists()
            lvl = len(m.group(1))
            txt = inline(m.group(2))
            slug = re.sub(r"[^a-z0-9]+", "-", m.group(2).lower()).strip("-")[:60]
            out.append(f'<h{lvl} id="{slug}">{txt}</h{lvl}>')
            i += 1
            continue

        # ---- hr ----
        if re.match(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$", line):
            close_lists()
            out.append("<hr/>")
            i += 1
            continue

        # ---- blockquote ----
        if line.strip().startswith(">"):
            close_lists()
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip()[1:].strip())
                i += 1
            out.append(f'<blockquote>{inline(" ".join(buf))}</blockquote>')
            continue

        # ---- lists ----
        m_ul = re.match(r"^\s*[-*+]\s+(.*)$", line)
        m_ol = re.match(r"^\s*\d+[.)]\s+(.*)$", line)
        if m_ul or m_ol:
            tag = "ul" if m_ul else "ol"
            if not list_stack or list_stack[-1] != tag:
                if list_stack:
                    out.append(f"</{list_stack.pop()}>")
                out.append(f"<{tag}>")
                list_stack.append(tag)
            content = m_ul.group(1) if m_ul else m_ol.group(1)
            # checkbox task list
            content = re.sub(r"^\[ \]\s*", "☐ ", content)
            content = re.sub(r"^\[[xX]\]\s*", "☑ ", content)
            out.append(f"<li>{inline(content)}</li>")
            i += 1
            continue

        # ---- blank ----
        if not line.strip():
            close_lists()
            i += 1
            continue

        # ---- paragraph ----
        close_lists()
        out.append(f"<p>{inline(line)}</p>")
        i += 1

    if in_code:
        out.append(f'<pre class="code"><code>{html.escape(chr(10).join(code_buf[1:]))}</code></pre>')
    close_lists()
    return "\n".join(out)


# ---------------------------------------------------------------- render
def results_table() -> str:
    p = REPORTS / "verify-report.json"
    if not p.exists():
        return (
            '<p class="muted">⚠️ Chưa có <code>reports/verify-report.json</code>. '
            'Chạy <code>py -3 scripts/manage.py test</code> để sinh kết quả.</p>'
        )
    data = json.loads(p.read_text(encoding="utf-8"))
    rows = []
    for r in data["results"]:
        icon = "✅" if r["ok"] else "⚠️"
        cls = "ok" if r["ok"] else "warn"
        rows.append(
            f"<tr class='{cls}'><td>{r['no']}</td><td>{html.escape(r['name'])}</td>"
            f"<td class='c'>{icon}</td><td>{html.escape(r.get('detail','') or '')}</td>"
            f"<td class='c'>{r.get('elapsed') or 0:.1f}s</td></tr>"
        )
    passed, total = data["passed"], data["total"]
    pct = round(passed / total * 100) if total else 0
    color = "#22c55e" if passed == total else "#f59e0b"
    return f"""
    <div class="score">
      <div class="score-num" style="color:{color}">{passed}/{total}</div>
      <div class="score-lbl">chức năng đạt ({pct}%)</div>
      <div class="score-time">chạy lúc {html.escape(data['generated_at'])}</div>
    </div>
    <div class="table-wrap"><table class="md-table verify">
      <thead><tr><th>#</th><th>Chức năng</th><th>Kết quả</th><th>Chi tiết</th><th>Thời gian</th></tr></thead>
      <tbody>{''.join(rows)}</tbody>
    </table></div>
    """


def urls_table() -> str:
    items = [
        ("🎬 Web player", "http://localhost/"),
        ("📊 Thống kê XML", "http://localhost/stat"),
        ("📊 Thống kê JSON", "http://localhost/api/status"),
        ("🔌 API Swagger", "http://localhost/api/docs"),
        ("📺 HLS live", "http://localhost/live/stream/index.m3u8"),
        ("📶 HLS ABR master", "http://localhost/abr/master.m3u8"),
        ("📼 HLS VOD", "http://localhost/vod/sample/index.m3u8"),
        ("📡 RTMP ingest", "rtmp://localhost:1935/live/stream"),
        ("🎞️ RTMP VOD", "rtmp://localhost:1935/vod/sample.mp4"),
        ("❤️ Health", "http://localhost/healthz"),
    ]
    rows = "".join(
        f"<tr><td>{n}</td><td><code>{html.escape(u)}</code></td></tr>" for n, u in items
    )
    return f'<div class="table-wrap"><table class="md-table"><tbody>{rows}</tbody></table></div>'


def build() -> Path:
    bao_cao = (DOCS / "BAO_CAO.md").read_text(encoding="utf-8")
    huong_dan = (DOCS / "HUONG_DAN.md").read_text(encoding="utf-8")

    body_report = md_to_html(bao_cao)
    body_guide = md_to_html(huong_dan)

    # chèn bảng kết quả thật vào chỗ placeholder (5.2 Kết quả đo được)
    results = results_table()
    anchor = re.search(
        r'<h3 id="[^"]*">\s*5\.2\s*Kết quả đo được\s*</h3>', body_report
    )
    if anchor:
        idx = anchor.end()
        body_report = (
            body_report[:idx]
            + '<h3>📊 Bảng kết quả kiểm thử thực tế</h3>'
            + results
            + body_report[idx:]
        )
    else:
        # fallback: chèn ngay sau mục 5.1 nếu không tìm thấy 5.2
        body_report += "<h2>📊 Kết quả kiểm thử thực tế</h2>" + results

    now = datetime.now().strftime("%H:%M, %d/%m/%Y")
    tpl = f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Báo cáo Project 3 — Hệ thống Streaming (UIT)</title>
<style>
:root {{
  --bg:#f7f9fc; --card:#fff; --txt:#1a2233; --muted:#5b6b85; --line:#dde5f0;
  --accent:#2563eb; --accent2:#0891b2; --code:#0f172a; --ok:#16a34a; --warn:#d97706;
}}
* {{ box-sizing:border-box; }}
body {{
  margin:0; background:var(--bg); color:var(--txt);
  font-family:"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
  line-height:1.65; font-size:15px;
}}
.wrap {{ display:flex; max-width:1400px; margin:0 auto; gap:28px; padding:0 20px; }}
nav.toc {{
  position:sticky; top:0; align-self:flex-start; max-height:100vh; overflow-y:auto;
  width:270px; flex:0 0 270px; padding:24px 12px 40px 0; font-size:13px;
}}
nav.toc h4 {{ margin:0 0 10px; font-size:12px; text-transform:uppercase;
  letter-spacing:.8px; color:var(--muted); }}
nav.toc a {{ display:block; color:var(--muted); text-decoration:none;
  padding:3px 8px; border-radius:6px; border-left:2px solid transparent; }}
nav.toc a:hover {{ color:var(--accent); background:#eef3fd; }}
nav.toc a.lvl3 {{ padding-left:18px; font-size:12.5px; }}
main {{ flex:1; min-width:0; padding:28px 0 80px; }}
header.hero {{
  background:linear-gradient(135deg,#1e3a8a,#0e7490);
  color:#fff; padding:42px 40px; border-radius:16px; margin-bottom:26px;
  box-shadow:0 12px 40px rgba(30,58,138,.25);
}}
header.hero h1 {{ margin:0 0 8px; font-size:30px; letter-spacing:.3px; }}
header.hero p {{ margin:4px 0; opacity:.9; font-size:14.5px; }}
header.hero .pillrow {{ margin-top:16px; display:flex; gap:8px; flex-wrap:wrap; }}
header.hero .pill {{ background:rgba(255,255,255,.16); padding:5px 12px;
  border-radius:999px; font-size:12.5px; }}
h2 {{ font-size:22px; margin:38px 0 14px; padding-bottom:8px;
  border-bottom:2px solid var(--line); }}
h3 {{ font-size:17px; margin:26px 0 10px; color:#0f3d75; }}
h4 {{ font-size:15px; margin:18px 0 8px; }}
p {{ margin:9px 0; }}
a {{ color:var(--accent); }}
hr {{ border:none; border-top:1px solid var(--line); margin:26px 0; }}
code {{
  background:#eef2f9; color:#0b3a6b; padding:1.5px 5px; border-radius:4px;
  font-family:ui-monospace,Consolas,"Courier New",monospace; font-size:13px;
}}
pre.code {{
  background:var(--code); color:#e2e8f0; padding:15px 17px; border-radius:10px;
  overflow-x:auto; font-size:12.8px; line-height:1.55; margin:12px 0;
}}
pre.code code {{ background:none; color:inherit; padding:0; font-size:inherit; }}
blockquote {{
  margin:12px 0; padding:11px 16px; background:#eff6ff;
  border-left:4px solid var(--accent); border-radius:0 8px 8px 0; color:#1e3a5f;
  font-size:14px;
}}
blockquote p {{ margin:0; }}
.table-wrap {{ overflow-x:auto; margin:14px 0; border-radius:10px;
  border:1px solid var(--line); background:var(--card); }}
.md-table {{ border-collapse:collapse; width:100%; font-size:13.5px; }}
.md-table th {{
  background:#f1f5fb; text-align:left; padding:10px 13px; font-weight:650;
  color:#334155; border-bottom:1.5px solid var(--line); white-space:nowrap;
}}
.md-table td {{ padding:9px 13px; border-bottom:1px solid #eef2f8; vertical-align:top; }}
.md-table tr:last-child td {{ border-bottom:none; }}
.md-table tbody tr:hover {{ background:#fafcff; }}
.md-table tr.ok td {{ background:#f0fdf4; }}
.md-table tr.warn td {{ background:#fffbeb; }}
.md-table td.c {{ text-align:center; white-space:nowrap; }}
ul,ol {{ margin:9px 0; padding-left:26px; }}
li {{ margin:4px 0; }}
.score {{
  display:flex; align-items:baseline; gap:14px; flex-wrap:wrap;
  background:var(--card); border:1px solid var(--line); border-radius:12px;
  padding:18px 22px; margin:16px 0;
}}
.score-num {{ font-size:38px; font-weight:800; line-height:1; }}
.score-lbl {{ font-size:15px; color:var(--muted); }}
.score-time {{ margin-left:auto; font-size:12.5px; color:var(--muted); }}
.section-badge {{
  display:inline-block; background:#e0edff; color:#1d4ed8; font-size:12px;
  padding:3px 10px; border-radius:999px; margin-bottom:8px; font-weight:600;
}}
.muted {{ color:var(--muted); }}
@media (max-width:980px) {{
  nav.toc {{ display:none; }}
  header.hero {{ padding:28px 22px; }}
  header.hero h1 {{ font-size:23px; }}
}}
@media print {{
  nav.toc {{ display:none; }}
  body {{ background:#fff; }}
  header.hero {{ box-shadow:none; }}
  pre.code {{ background:#f4f6fa; color:#111; border:1px solid #ddd; }}
  .md-table tr {{ page-break-inside:avoid; }}
}}
</style>
</head>
<body>
<div class="wrap">
  <nav class="toc">
    <h4>📑 Mục lục báo cáo</h4>
    <div id="toc-report"></div>
    <h4 style="margin-top:22px">🧭 Hướng dẫn</h4>
    <div id="toc-guide"></div>
  </nav>
  <main>
    <header class="hero">
      <h1>🎬 Project 3 — Xây dựng Hệ thống Streaming</h1>
      <p>Môn: Công nghệ Truyền thông Đa phương tiện</p>
      <p>Khoa Mạng máy tính &amp; Truyền thông — UIT · GVHD: ThS. Đỗ Thị Hương Lan</p>
      <div class="pillrow">
        <span class="pill">nginx 1.18.0</span>
        <span class="pill">nginx-rtmp-module</span>
        <span class="pill">HLS + ABR</span>
        <span class="pill">RTMP ingest</span>
        <span class="pill">Docker Compose</span>
        <span class="pill">FastAPI</span>
      </div>
    </header>

    <section id="report">
      {body_report}
    </section>

    <hr/>
    <section id="guide">
      <span class="section-badge">PHỤ LỤC</span>
      {body_guide}
    </section>

    <hr/>
    <footer style="color:var(--muted);font-size:12.5px;padding-bottom:20px">
      📄 Báo cáo sinh tự động lúc {now} · nginx + nginx-rtmp-module · UIT
    </footer>
  </main>
</div>

<script>
// Sinh mục lục từ heading (bỏ emoji đầu dòng cho gọn)
(function () {{
  var EMOJI = /^[\\p{{Emoji_Presentation}}\\p{{Extended_Pictographic}}\\s]+/u;
  function buildToc(rootId, targetId) {{
    var root = document.getElementById(rootId);
    var target = document.getElementById(targetId);
    if (!root || !target) return;
    root.querySelectorAll('h2, h3').forEach(function (h) {{
      var a = document.createElement('a');
      a.href = '#' + h.id;
      a.textContent = h.textContent.replace(EMOJI, '');
      if (h.tagName === 'H3') a.className = 'lvl3';
      target.appendChild(a);
    }});
  }}
  buildToc('report', 'toc-report');
  buildToc('guide', 'toc-guide');
}})();
</script>
</body>
</html>
"""
    out = DOCS / "BAO_CAO.html"
    out.write_text(tpl, encoding="utf-8")
    return out


if __name__ == "__main__":
    p = build()
    print(f"✅ Đã sinh báo cáo: {p}")
    print(f"   Kích thước: {p.stat().st_size // 1024} KB")
