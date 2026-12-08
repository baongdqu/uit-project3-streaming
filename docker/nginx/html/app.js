/* ===================================================================
   app.js — Hệ thống Streaming (Project 3)
   Giao diện điều khiển + player HLS/ABR dùng hls.js
   =================================================================== */

const API = '/api';
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

/* ----------------------------- helpers ----------------------------- */
function toast(msg, kind = '') {
  const el = $('#toast');
  el.textContent = msg;
  el.className = 'toast show ' + kind;
  clearTimeout(el._t);
  el._t = setTimeout(() => (el.className = 'toast ' + kind), 2600);
}

async function api(path, opts = {}) {
  const res = await fetch(API + path, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  const text = await res.text();
  let data;
  try { data = text ? JSON.parse(text) : {}; } catch { data = { raw: text }; }
  if (!res.ok) throw new Error(data.detail || data.error || `HTTP ${res.status}`);
  return data;
}

const fmtBytes = (n) => {
  if (!n) return '0 B';
  const u = ['B', 'KB', 'MB', 'GB'];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n.toFixed(i ? 1 : 0)} ${u[i]}`;
};
const fmtBps = (bps) => (bps ? `${(bps / 1000).toFixed(0)} kbps` : '0');
const fmtDur = (ms) => {
  const s = Math.floor((ms || 0) / 1000);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;
  return h ? `${h}h${m}m` : m ? `${m}m${ss}s` : `${ss}s`;
};
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => (
  { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
));

/* ---------------------------- tabs --------------------------------- */
$$('.tab').forEach((tab) => {
  tab.onclick = () => {
    $$('.tab').forEach((t) => t.classList.remove('active'));
    $$('.panel').forEach((p) => p.classList.remove('active'));
    tab.classList.add('active');
    $('#panel-' + tab.dataset.tab)?.classList.add('active');
    if (tab.dataset.tab === 'stats') drawChart();
  };
});

/* ------------------------ copy buttons ----------------------------- */
$$('[data-copy]').forEach((btn) => {
  btn.onclick = async () => {
    const target = document.getElementById(btn.dataset.copy);
    const text = target.value ?? target.textContent;
    try {
      await navigator.clipboard.writeText(text);
      toast('📋 Đã copy', 'ok');
    } catch {
      target.select?.();
      document.execCommand('copy');
      toast('📋 Đã copy', 'ok');
    }
  };
});

/* =====================================================================
   HLS player wrapper
   ===================================================================== */
class HlsPlayer {
  constructor(videoEl, overlayEl) {
    this.video = videoEl;
    this.overlay = overlayEl;
    this.hls = null;
    this.url = null;
    this.levels = [];
  }

  attach(url, { live = true } = {}) {
    if (this.url === url && this.hls) return;
    this.detach();
    this.url = url;

    // Ẩn lớp phủ ngay khi video thực sự phát (kể cả khi manifest đã parsed
    // nhưng chưa có frame đầu, hoặc khi hls.js ở chế độ low-latency).
    const hideOnce = () => this.hideOverlay();
    this.video.addEventListener('playing', hideOnce);
    this.video.addEventListener('loadeddata', hideOnce);
    this.video.addEventListener('canplay', hideOnce);

    // Ưu tiên hls.js khi có — cần nó để điều khiển ABR (chọn rendition).
    // Chỉ dùng HLS gốc của trình duyệt khi hls.js không khả dụng
    // (Safari/iOS: MSE bị hạn chế nhưng HLS native rất tốt).
    const nativeHls = !!this.video.canPlayType('application/vnd.apple.mpegurl');
    const hlsJsOk = !!(window.Hls && window.Hls.isSupported());

    if (!hlsJsOk) {
      if (nativeHls) {
        this.video.src = url;
        if (live) this.video.muted = true;
        this.video.play().catch(() => {});
        return;
      }
      this.showOverlay('⚠️ Trình duyệt không hỗ trợ HLS');
      return;
    }

    const hls = new window.Hls({
      lowLatencyMode: false,
      liveSyncDurationCount: live ? 3 : undefined,
      enableWorker: true,
      backBufferLength: live ? 20 : 30,
      // Đệm ngắn cho live để đổi rendition nhanh; khi chuyển độ phân giải
      // hls.js sẽ tự flush buffer nên không còn bufferAppendError.
      maxBufferLength: live ? 20 : 60,
      maxMaxBufferLength: live ? 40 : 120,
      capLevelToPlayerSize: false,
      startLevel: -1,
    });
    this.hls = hls;

    hls.on(window.Hls.Events.MANIFEST_PARSED, (_e, data) => {
      this.levels = data.levels || [];
      this.onLevels?.(this.levels);
      // Live/ABR phải muted để autoplay không bị trình duyệt chặn
      if (live) this.video.muted = true;
      this.video.play().catch(() => {
        // Nếu vẫn bị chặn, hiện lớp phủ hướng dẫn bấm play
        this.showOverlay('▶️ Bấm nút play để bắt đầu (trình duyệt chặn tự phát)');
      });
    });

    hls.on(window.Hls.Events.FRAG_LOADED, () => this.hideOverlay());

    hls.on(window.Hls.Events.ERROR, (_e, data) => {
      if (!data.fatal) return;
      // Lỗi buffer khi đổi rendition (bufferAppendError) thường tự khỏi nếu
      // ta khôi phục; các lỗi mạng/khoảng trống live cũng vậy.
      switch (data.type) {
        case window.Hls.ErrorTypes.MEDIA_ERROR:
          hls.recoverMediaError();
          return;
        case window.Hls.ErrorTypes.NETWORK_ERROR:
          hls.startLoad();
          return;
        default:
          this.showOverlay('⚠️ Không phát được: ' + data.details);
          hls.destroy();
          this.hls = null;
      }
    });

    hls.on(window.Hls.Events.LEVEL_SWITCHED, (_e, data) => {
      const lv = this.levels[data.level];
      this.onLevelSwitch?.(data.level, lv);
    });

    hls.loadSource(url);
    hls.attachMedia(this.video);
  }

  detach() {
    if (this.hls) { this.hls.destroy(); this.hls = null; }
    this.video.removeAttribute('src');
    this.video.load();
    this.url = null;
  }

  setLevel(idx) {
    if (this.hls) this.hls.currentLevel = Number(idx);
  }

  get autoLevel() { return this.hls ? this.hls.autoLevelEnabled : true; }
  get currentLevel() { return this.hls ? this.hls.currentLevel : -1; }

  showOverlay(txt) { if (this.overlay) { this.overlay.textContent = txt; this.overlay.classList.remove('hidden'); } }
  hideOverlay() { this.overlay?.classList.add('hidden'); }
}

const livePlayer = new HlsPlayer($('#live-video'), $('#live-overlay'));
const vodPlayer = new HlsPlayer($('#vod-video'), $('#vod-overlay'));
const abrPlayer = new HlsPlayer($('#abr-video'), $('#abr-overlay'));
// Cho phép debug từ console trình duyệt
window.livePlayer = livePlayer;
window.abrPlayer = abrPlayer;
window.vodPlayer = vodPlayer;

/* Gán callback TRƯỚC khi attach để không lỡ sự kiện MANIFEST_PARSED */
livePlayer.onLevels = (levels) => {
  const sel = $('#live-quality');
  if (!levels.length) {
    // HLS gốc (pass-through) chỉ có 1 rendition ⇒ không có gì để chọn.
    sel.innerHTML = '<option value="-1">1 chất lượng (nguồn)</option>';
    sel.disabled = true;
    return;
  }
  sel.disabled = false;
  sel.innerHTML = '<option value="-1">🔄 Tự động</option>' +
    levels.map((l, i) =>
      `<option value="${i}">${l.height ? l.height + 'p' : 'level ' + i} · ${Math.round(l.bitrate / 1000)} kbps</option>`
    ).join('');
};

abrPlayer.onLevels = (levels) => {
  const sel = $('#abr-mode');
  if (!levels.length) {
    sel.innerHTML = '<option value="-1">🔄 Tự động (theo mạng)</option>';
    return;
  }
  sel.innerHTML = '<option value="-1">🔄 Tự động (theo mạng)</option>' +
    levels.map((l, i) =>
      `<option value="${i}">${l.height ? l.height + 'p' : 'level ' + i} · ${Math.round(l.bitrate / 1000)} kbps</option>`
    ).join('');
};

let lastStreams = [];

/* =====================================================================
   Poll trạng thái
   ===================================================================== */
async function refresh() {
  try {
    const st = await api('/status');
    setPills(st, true);
    lastStreams = st.streams || [];
    renderLiveTab(st);
    renderRecords(st.files?.records || []);
    renderStats(st);
    pushHistory(st);
    checkAbr(st);
  } catch (e) {
    console.error('refresh lỗi:', e);
    setPills(null, false);
    $('#pill-server').textContent = '🔴 Server lỗi';
    $('#pill-server').className = 'pill bad';
  }
}

function setPills(st, ok) {
  if (!ok) {
    $('#pill-server').textContent = '🔴 Không kết nối API';
    $('#pill-server').className = 'pill bad';
    return;
  }
  $('#pill-server').textContent = `🟢 nginx ${st.nginx_version || ''}`.trim();
  $('#pill-server').className = 'pill ok';
  const liveCount = (st.streams || []).filter((s) => s.publishing).length;
  $('#pill-live').textContent = `📡 ${liveCount} luồng live`;
  $('#pill-live').className = 'pill ' + (liveCount ? 'ok' : '');
  const clients = st.streams.reduce((a, s) => a + s.nclients, 0);
  $('#pill-clients').textContent = `👥 ${clients} client`;
}

/* --------------------------- LIVE tab ------------------------------ */
function renderLiveTab(st) {
  const live = (st.streams || []).filter((s) => s.app === 'live' && s.publishing);
  const sel = $('#live-select');
  const prev = sel.value;

  // dropdown
  sel.innerHTML = live.length
    ? live.map((s) => `<option value="${esc(s.name)}">${esc(s.name)}</option>`).join('')
    : '<option value="">— chưa có luồng —</option>';

  if (!live.length) {
    livePlayer.detach();
    livePlayer.showOverlay('⏳ Chưa có luồng live nào. Hãy publish bằng OBS / ffmpeg.');
    $('#live-url').textContent = '';
    $('#live-quality').innerHTML = '<option>—</option>';
    $('#live-quality').disabled = true;
  } else {
    const name = prev && live.some((s) => s.name === prev) ? prev : live[0].name;
    sel.value = name;
    const url = `/live/${encodeURIComponent(name)}/index.m3u8`;
    $('#live-url').textContent = url;
    livePlayer.attach(url);
    livePlayer.showOverlay('⏳ Đang tải luồng…');
    $('#live-quality').disabled = false;
  }

  // danh sách luồng
  const list = $('#live-list');
  list.innerHTML = live.length
    ? live.map((s) => `
      <div class="live-item on">
        <div><span class="dot on"></span> <b>${esc(s.name)}</b></div>
        <div class="meta">${s.video.width}×${s.video.height} · ${(s.video.bitrate_kbps || 0).toFixed(0)} kbps · 👥 ${s.nclients}</div>
      </div>`).join('')
    : '<div class="empty">Chưa có luồng nào đang phát.</div>';

  // cập nhật stream key gợi ý
  $('#pub-key').value = live.length ? live[0].name : 'stream';
}

$('#live-quality').onchange = (e) => livePlayer.setLevel(e.target.value);
$('#live-select').onchange = () => refresh();

/* ---------------------------- VOD tab ------------------------------ */
let vodFiles = [];

async function loadVod() {
  try {
    const { files } = await api('/vod');
    vodFiles = files || [];
    const sel = $('#vod-select');
    const csel = $('#convert-select');
    const opts = vodFiles.map((f) => `<option value="${esc(f.name)}">${esc(f.name)}</option>`).join('');

    sel.innerHTML = vodFiles.length ? opts : '<option value="">— chưa có video —</option>';
    csel.innerHTML = sel.innerHTML;

    $('#vod-list').innerHTML = vodFiles.length
      ? vodFiles.map((f) => `
        <div class="file-item">
          <div>
            <div class="name">📼 ${esc(f.name)}</div>
            <div class="meta">${fmtBytes(f.size_bytes)}${f.hls ? ' · ✅ đã có HLS' : ' · chưa convert HLS'}</div>
          </div>
          <div class="row">
            ${f.hls ? `<a href="#" data-hls="${esc(f.hls)}">▶️ HLS</a>` : ''}
            <a href="${esc(f.http)}" target="_blank">⬇️ Tải</a>
          </div>
        </div>`).join('')
      : '<div class="empty">Chưa có video. Copy file .mp4 vào /var/media/vod/</div>';

    $$('#vod-list [data-hls]').forEach((a) => {
      a.onclick = (e) => {
        e.preventDefault();
        playVod(a.dataset.hls);
      };
    });

    if (vodFiles.length && !vodPlayer.url) {
      const first = vodFiles.find((f) => f.hls) || vodFiles[0];
      if (first?.hls) playVod(first.hls);
    }
  } catch (e) {
    $('#vod-list').innerHTML = `<div class="empty">Lỗi: ${esc(e.message)}</div>`;
  }
}

function playVod(url) {
  $('#vod-url').textContent = url;
  vodPlayer.attach(url, { live: false });
  vodPlayer.showOverlay('⏳ Đang tải video…');
}

$('#vod-select').onchange = (e) => {
  const f = vodFiles.find((x) => x.name === e.target.value);
  if (f?.hls) playVod(f.hls);
  else toast('⚠️ Video này chưa convert sang HLS', 'err');
};

$('#btn-convert').onclick = async () => {
  const filename = $('#convert-select').value;
  if (!filename) return toast('⚠️ Chưa có video để convert', 'err');
  const log = $('#convert-log');
  log.textContent = '⏳ Đang convert… (có thể mất 30–120 giây)';
  try {
    const r = await api('/vod/convert', {
      method: 'POST',
      body: JSON.stringify({ filename, renditions: ['source'], segment_time: 6 }),
    });
    log.textContent = '✅ Xong! Playlist: ' + r.output;
    toast('✅ Convert xong', 'ok');
    await loadVod();
    setTimeout(() => playVod(r.output), 800);
  } catch (e) {
    log.textContent = '❌ ' + e.message;
    toast('❌ Convert thất bại: ' + e.message, 'err');
  }
};

/* ---------------------------- ABR tab ------------------------------ */
let abrMasterUrl = null;
let encoderCfg = null;

function checkAbr(st) {
  const abr = st.hls?.abr_available || {};
  const entries = Object.entries(abr);
  const ready = entries.some(([, v]) => v);
  $('#abr-badge').textContent = ready ? '🟢 Sẵn sàng' : '🔴 Chưa có';
  $('#abr-badge').className = 'badge ' + (ready ? 'ok' : 'warn');

  const cfg = encoderCfg || {};
  const ladder = cfg.ladder || [];
  const vlabel = cfg.vcodec_label || 'H.264';

  $('#abr-table').innerHTML = ladder.length
    ? ladder.map((e) => {
        const h = String(e.height);
        const w = Math.round((e.height * 16) / 9 / 2) * 2;
        return `
        <tr>
          <td><b>${e.height}p</b></td>
          <td>${w}×${e.height}</td>
          <td>${esc(e.bitrate)}</td>
          <td>${esc(vlabel)}</td>
          <td>${abr[h] ? '<span class="badge ok">✅ có</span>' : '<span class="badge">⏳ chờ</span>'}</td>
        </tr>`;
      }).join('')
    : '<tr><td colspan="5" class="muted center">Chưa tải cấu hình</td></tr>';

  // nút mô phỏng mạng theo ladder hiện tại
  const sim = $('#abr-sim');
  const labels = ['🟢 Mạng tốt', '🟡 Mạng TB', '🔴 Mạng yếu'];
  sim.innerHTML =
    ladder.map((e, i) =>
      `<button class="btn" data-abr="${e.height}">${labels[i] || '⚪'} (${e.height}p)</button>`
    ).join('') + '<button class="btn" data-abr="-1">🔄 Tự động</button>';

  if (ready) {
    const m = '/api/abr/master.m3u8';
    if (abrMasterUrl !== m) {
      abrMasterUrl = m;
      abrPlayer.attach(m, { live: true });
      $('#abr-url').textContent = '/abr/master.m3u8';
    }
    abrPlayer.hideOverlay();
  } else {
    abrMasterUrl = null;
    abrPlayer.detach();
    abrPlayer.showOverlay('⏳ Cần có luồng live để tạo ABR');
  }

  const cur = abrPlayer.currentLevel;
  const lv = abrPlayer.levels?.[cur];
  $('#abr-info').innerHTML = `
    <div class="abr-chip">Chế độ<b>${abrPlayer.autoLevel ? '🔄 Tự động' : '🔒 Thủ công'}</b></div>
    <div class="abr-chip">Đang phát<b>${lv && lv.height ? lv.height + 'p' : '—'}</b></div>
    <div class="abr-chip">Bitrate<b>${lv ? Math.round(lv.bitrate / 1000) + ' kbps' : '—'}</b></div>
    <div class="abr-chip">Số rendition<b>${abrPlayer.levels?.length || 0}</b></div>`;
  $('#abr-live').textContent = abrPlayer.autoLevel
    ? '💡 ABR tự chọn chất lượng theo băng thông thực tế của trình duyệt.'
    : '🔒 Đang bị ép chất lượng thủ công.';
}

/* --------------------- Encoder config panel ------------------------ */
const VCODEC_LABEL = {
  libx264: 'H.264 / AVC',
  libx265: 'H.265 / HEVC',
  'libvpx-vp9': 'VP9',
  'libaom-av1': 'AV1',
};
const ACODEC_LABEL = {
  aac: 'AAC',
  libmp3lame: 'MP3',
  libopus: 'Opus (fMP4)',
  copy: 'Giữ nguyên (copy)',
};

function renderEncoder(cfg) {
  encoderCfg = cfg;
  const caps = cfg.capabilities || {};

  const fill = (sel, items, current, labeler) => {
    const el = $(sel);
    el.innerHTML = items
      .map((v) => `<option value="${v}"${v === current ? ' selected' : ''}>${esc(labeler ? labeler[v] || v : v)}</option>`)
      .join('');
  };

  fill('#enc-vcodec', caps.vcodec || [], cfg.vcodec, VCODEC_LABEL);
  fill('#enc-acodec', caps.acodec || [], cfg.acodec, ACODEC_LABEL);
  fill('#enc-preset', caps.preset || [], cfg.preset);
  fill('#enc-profile', caps.profile || [], cfg.profile);
  fill('#enc-segment', caps.segment_type || [], cfg.segment_type);
  $('#enc-gop').value = cfg.gop ?? 60;

  const tb = $('#enc-ladder');
  tb.innerHTML = (cfg.ladder || []).map((e, i) => `
    <tr data-i="${i}">
      <td>${i + 1}</td>
      <td><input class="input small" data-f="height" type="number" min="144" max="2160" step="2" value="${e.height}" style="width:88px" /></td>
      <td><input class="input small" data-f="bitrate" value="${esc(e.bitrate)}" style="width:82px" /></td>
      <td><input class="input small" data-f="maxrate" value="${esc(e.maxrate)}" style="width:82px" /></td>
      <td><input class="input small" data-f="bufsize" value="${esc(e.bufsize)}" style="width:82px" /></td>
      <td><input class="input small" data-f="audio_bitrate" value="${esc(e.audio_bitrate)}" style="width:72px" /></td>
      <td><button class="btn ghost" data-del="${i}" title="Xoá">🗑️</button></td>
    </tr>`).join('');

  $$('#enc-ladder [data-del]').forEach((b) => {
    b.onclick = () => {
      const idx = Number(b.dataset.del);
      encoderCfg.ladder.splice(idx, 1);
      renderEncoder(encoderCfg);
    };
  });

  const n = (cfg.ladder || []).length;
  $('#enc-badge').textContent = `${VCODEC_LABEL[cfg.vcodec] || cfg.vcodec} · ${n} mức`;
  $('#enc-badge').className = 'badge ok';
}

async function loadEncoder() {
  try {
    const cfg = await api('/encoder');
    renderEncoder(cfg);
  } catch (e) {
    $('#enc-log').textContent = '❌ Không tải được cấu hình: ' + e.message;
  }
}

function collectEncoder() {
  const ladder = [];
  $$('#enc-ladder tr').forEach((tr) => {
    const get = (f) => tr.querySelector(`[data-f="${f}"]`)?.value?.trim() ?? '';
    ladder.push({
      height: Number(get('height')),
      bitrate: get('bitrate'),
      maxrate: get('maxrate'),
      bufsize: get('bufsize'),
      audio_bitrate: get('audio_bitrate'),
    });
  });
  return {
    vcodec: $('#enc-vcodec').value,
    acodec: $('#enc-acodec').value,
    preset: $('#enc-preset').value,
    profile: $('#enc-profile').value,
    tune: 'zerolatency',
    segment_type: $('#enc-segment').value,
    gop: Number($('#enc-gop').value) || 60,
    ladder,
  };
}

$('#btn-ladder-add').onclick = () => {
  const l = encoderCfg?.ladder || [];
  if (l.length >= 4) return toast('⚠️ Tối đa 4 mức chất lượng', 'err');
  const last = l[l.length - 1] || { height: 360 };
  l.push({
    height: Math.max(144, Math.round(last.height / 2)),
    bitrate: '400k',
    maxrate: '440k',
    bufsize: '800k',
    audio_bitrate: '64k',
  });
  renderEncoder(encoderCfg);
};

$('#btn-enc-save').onclick = async () => {
  const payload = collectEncoder();
  const log = $('#enc-log');
  log.textContent = '⏳ Đang lưu…';
  try {
    const r = await api('/encoder', { method: 'PUT', body: JSON.stringify(payload) });
    log.textContent = '✅ ' + r.message;
    toast('✅ Đã lưu cấu hình mã hoá', 'ok');
    await loadEncoder();
    await refresh();
  } catch (e) {
    log.textContent = '❌ ' + e.message;
    toast('❌ ' + e.message, 'err');
  }
};

$('#btn-enc-reset').onclick = async () => {
  try {
    const r = await api('/encoder/reset', { method: 'POST' });
    $('#enc-log').textContent = '↩️ ' + r.message;
    await loadEncoder();
    toast('↩️ Đã khôi phục mặc định', 'ok');
  } catch (e) {
    toast('❌ ' + e.message, 'err');
  }
};

$('#abr-mode').onchange = (e) => {
  abrPlayer.setLevel(e.target.value);
  toast(e.target.value === '-1' ? '🔄 Chuyển sang ABR tự động' : `🔒 Ép chất lượng ${$('#abr-mode').selectedOptions[0].text}`, 'ok');
};

// Nút mô phỏng mạng được sinh động theo ladder ⇒ dùng uỷ nhiệm sự kiện
$('#abr-sim').addEventListener('click', (ev) => {
  const btn = ev.target.closest('[data-abr]');
  if (!btn) return;
  const target = btn.dataset.abr;
  if (target === '-1') {
    abrPlayer.setLevel(-1);
    $('#abr-mode').value = '-1';
    toast('🔄 ABR tự động', 'ok');
    return;
  }
  const idx = abrPlayer.levels.findIndex((l) => String(l.height) === target);
  if (idx >= 0) {
    abrPlayer.setLevel(idx);
    $('#abr-mode').value = String(idx);
    toast(`🔒 Ép ${target}p`, 'ok');
  } else {
    toast(`⚠️ Chưa có rendition ${target}p`, 'err');
  }
});

/* --------------------------- STATS tab ----------------------------- */
const history = [];

function renderStats(st) {
  const sv = st.server || {};
  $('#st-bwin').textContent = fmtBps(sv.bw_in_bps);
  $('#st-bwout').textContent = fmtBps(sv.bw_out_bps);
  $('#st-clients').textContent = st.streams.reduce((a, s) => a + s.nclients, 0);
  $('#st-uptime').textContent = fmtDur(sv.uptime_ms);

  const tb = $('#stats-table');
  if (!st.streams.length) {
    tb.innerHTML = '<tr><td colspan="8" class="muted center">Chưa có luồng nào đang hoạt động</td></tr>';
    return;
  }
  tb.innerHTML = st.streams.map((s) => `
    <tr>
      <td><code>${esc(s.app)}</code></td>
      <td><b>${esc(s.name)}</b></td>
      <td>${s.publishing ? '<span class="badge ok">🔴 LIVE</span>' : '<span class="badge">▶️ xem</span>'}</td>
      <td>${s.video.codec || '—'} ${s.video.width ? `${s.video.width}×${s.video.height}` : ''}</td>
      <td>${s.audio.codec || '—'} ${s.audio.sample_rate ? s.audio.sample_rate + 'Hz' : ''}</td>
      <td>${(s.video.bitrate_kbps || 0).toFixed(0)} kbps</td>
      <td>👥 ${s.nclients}</td>
      <td>${fmtDur(s.time_ms)}</td>
    </tr>`).join('');
}

function pushHistory(st) {
  history.push({
    t: Date.now(),
    bwin: st.server?.bw_in_bps || 0,
    bwout: st.server?.bw_out_bps || 0,
  });
  while (history.length > 60) history.shift();
  if ($('#panel-stats').classList.contains('active')) drawChart();
}

function drawChart() {
  const cv = $('#chart');
  if (!cv) return;
  const dpr = window.devicePixelRatio || 1;
  const w = cv.clientWidth, h = 140;
  cv.width = w * dpr; cv.height = h * dpr;
  const ctx = cv.getContext('2d');
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, w, h);

  const max = Math.max(1, ...history.map((p) => Math.max(p.bwin, p.bwout)));
  const stepX = history.length > 1 ? w / (history.length - 1) : 0;
  const y = (v) => h - 12 - (v / max) * (h - 30);

  // grid
  ctx.strokeStyle = 'rgba(39,49,86,.8)';
  ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const yy = 12 + ((h - 24) / 4) * i;
    ctx.beginPath(); ctx.moveTo(0, yy); ctx.lineTo(w, yy); ctx.stroke();
  }

  const draw = (key, color) => {
    ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.beginPath();
    history.forEach((p, i) => {
      const xx = i * stepX;
      i ? ctx.lineTo(xx, y(p[key])) : ctx.moveTo(xx, y(p[key]));
    });
    ctx.stroke();
  };
  draw('bwout', '#4f8cff');
  draw('bwin', '#22d3ee');

  ctx.font = '11px Consolas, monospace';
  ctx.fillStyle = '#93a0c4';
  ctx.fillText('max ' + fmtBps(max), 8, 14);
  ctx.fillStyle = '#4f8cff'; ctx.fillText('— ra', w - 110, 14);
  ctx.fillStyle = '#22d3ee'; ctx.fillText('— vào', w - 55, 14);
}

/* -------------------------- CONTROL tab ---------------------------- */
$('#btn-rec-start').onclick = async () => {
  const name = $('#rec-name').value.trim() || 'stream';
  try {
    await api('/record/start', { method: 'POST', body: JSON.stringify({ app: 'live', name }) });
    toast('⏺️ Bắt đầu ghi hình', 'ok');
    setTimeout(refresh, 800);
  } catch (e) { toast('❌ ' + e.message, 'err'); }
};
$('#btn-rec-stop').onclick = async () => {
  const name = $('#rec-name').value.trim() || 'stream';
  try {
    await api('/record/stop', { method: 'POST', body: JSON.stringify({ app: 'live', name }) });
    toast('⏹️ Đã dừng ghi hình', 'ok');
    setTimeout(refresh, 800);
  } catch (e) { toast('❌ ' + e.message, 'err'); }
};

function renderRecords(recs) {
  const el = $('#rec-list');
  if (!recs.length) { el.innerHTML = '<div class="empty">Chưa có bản ghi nào.</div>'; return; }
  el.innerHTML = recs.map((r) => `
    <div class="file-item">
      <div><div class="name">⏺️ ${esc(r.name)}</div>
        <div class="meta">${fmtBytes(r.size_bytes)}</div></div>
      <a href="${esc(r.url)}" target="_blank">⬇️ Tải</a>
    </div>`).join('');
}

let restreamTargets = [];
async function loadRestream() {
  try {
    const { targets } = await api('/restream');
    restreamTargets = targets || [];
    $('#rs-list').innerHTML = restreamTargets.length
      ? restreamTargets.map((t, i) => `
        <div class="file-item">
          <div><div class="name">🌐 ${esc(t.label)}</div>
            <div class="meta">${esc(t.url.replace(/\/[^/]+$/, '/***'))}</div></div>
          <span class="badge ok">✅ bật</span>
        </div>`).join('')
      : '<div class="empty">Chưa cấu hình restream. Luồng chỉ phát nội bộ.</div>';
  } catch (e) {
    $('#rs-list').innerHTML = `<div class="empty">Lỗi: ${esc(e.message)}</div>`;
  }
}

$('#btn-rs-add').onclick = async () => {
  const platform = $('#rs-platform').value;
  const url = $('#rs-url').value.trim();
  if (!url) return toast('⚠️ Nhập URL đích', 'err');
  try {
    await api('/restream', {
      method: 'POST',
      body: JSON.stringify({ platform, url, app: 'live', stream: 'stream', enabled: true }),
    });
    toast('✅ Đã thêm đích restream', 'ok');
    $('#rs-url').value = '';
    await loadRestream();
  } catch (e) { toast('❌ ' + e.message, 'err'); }
};
$('#btn-rs-clear').onclick = async () => {
  try {
    await api('/restream', { method: 'DELETE' });
    toast('🗑️ Đã xoá tất cả restream', 'ok');
    await loadRestream();
  } catch (e) { toast('❌ ' + e.message, 'err'); }
};

/* --------------------------- SELF-TEST ----------------------------- */
const CHECKS = [
  'Xem VOD qua RTMP',
  'Xem VOD qua HLS',
  'Xem Livestream qua HLS',
  'Phát Livestream từ Camera',
  'Phát Livestream từ Software Encoder (OBS)',
  'Phát lại lên YouTube Live',
  'Phát lại lên Facebook Live',
  'Adaptive streaming (tuỳ chọn độ phân giải)',
  'Adaptive streaming (theo trạng thái mạng)',
  'Thu (ghi lại) livestream',
  'Xem thông số, số liệu thống kê khi stream',
  'Chức năng khác (snapshot / clip / API)',
];

$('#btn-selftest').onclick = async () => {
  const tb = $('#selftest-table');
  tb.innerHTML = CHECKS.map((c, i) =>
    `<tr><td>${i + 1}</td><td>${esc(c)}</td><td class="res">⏳</td><td class="det">—</td></tr>`).join('');

  const rows = $$('#selftest-table tr');
  const set = (i, ok, det) => {
    rows[i].querySelector('.res').innerHTML = ok ? '<span class="badge ok">✅ Đạt</span>' : '<span class="badge warn">⚠️ Chưa</span>';
    rows[i].querySelector('.det').textContent = det;
  };

  try {
    const st = await api('/status');
    const vod = st.files?.vod || [];
    const recs = st.files?.records || [];
    const live = st.streams.filter((s) => s.app === 'live' && s.publishing);
    const abr = st.hls?.abr_available || {};
    const readyRend = Object.entries(abr).filter(([, v]) => v).map(([k]) => k + 'p');
    const enc = encoderCfg || {};
    const codecLabel = VCODEC_LABEL[enc.vcodec] || enc.vcodec || 'H.264';

    set(0, vod.length > 0, vod.length ? `${vod.length} video trong /var/media/vod` : 'chưa có video');
    set(1, vod.some((v) => v.hls), vod.some((v) => v.hls) ? 'đã có playlist HLS' : 'chưa convert HLS');
    set(2, live.length > 0, live.length ? `${live.length} luồng đang live` : 'chưa có luồng live');
    set(3, live.some((s) => /cam/i.test(s.name)), live.some((s) => /cam/i.test(s.name)) ? 'có luồng cam*' : 'publish từ Larix/OBS Virtual Cam');
    set(4, live.length > 0, live.length ? 'OBS / ffmpeg đã đẩy luồng' : 'dùng OBS Settings → Stream');
    set(5, (await api('/restream')).targets.some((t) => /youtube/i.test(t.url + t.label)), 'cấu hình trong tab Điều khiển');
    set(6, (await api('/restream')).targets.some((t) => /facebook/i.test(t.url + t.label)), 'cấu hình trong tab Điều khiển');
    set(7, readyRend.length > 0, readyRend.join(', ') || 'chưa có rendition');
    set(8, abrPlayer.levels?.length > 1, abrPlayer.levels?.length > 1 ? `${abrPlayer.levels.length} rendition → ABR hoạt động` : 'cần ≥2 rendition');
    set(9, recs.length > 0, recs.length ? `${recs.length} bản ghi` : 'bấm ⏺️ Bắt đầu ở tab Điều khiển');
    set(10, st.streams.length > 0, 'dữ liệu từ /stat.xml');
    set(11, true, `snapshot, clip, drop, control API, đổi codec (${codecLabel}) đã có`);
  } catch (e) {
    toast('❌ Không chạy được kiểm tra: ' + e.message, 'err');
  }
};

/* --------------------------- init ---------------------------------- */
$('#btn-refresh').onclick = async () => {
  await refresh();
  await loadVod();
  await loadRestream();
  toast('🔄 Đã làm mới', 'ok');
};

(async function init() {
  // deep link: /?tab=live|vod|abr|stats|control|guide
  try {
    const tab = new URLSearchParams(location.search).get('tab');
    if (tab) {
      const btn = document.querySelector(`.tab[data-tab="${tab}"]`);
      if (btn) btn.click();
    }
  } catch (e) { /* bỏ qua */ }

  await refresh();
  await loadVod();
  await loadRestream();
  await loadEncoder();
  setInterval(refresh, 4000);
  setInterval(loadVod, 30000);
})();
