/* ===================================================================
   sw.js — Service worker cho PWA "Hệ thống Streaming"
   Chiến lược:
     • Vỏ ứng dụng (HTML/CSS/JS/icons): cache-first → mở app tức thì,
       vẫn dùng được khi mạng chập chờn.
     • HLS (.m3u8/.ts/.m4s), /api, /stat: network-first, KHÔNG cache
       (dữ liệu thời gian thực, cache sẽ làm player bị "đứng hình").
   =================================================================== */

const VERSION = 'streaming-v1'
const SHELL = [
  '/',
  '/index.html',
  '/style.css',
  '/app.js',
  '/vod-videojs.html',
  '/vendor/video.min.js',
  '/vendor/video-js.min.css',
  '/manifest.webmanifest',
  '/icons/icon-192.png',
  '/icons/icon-512.png',
  '/poster-live.svg',
  '/poster-vod.svg',
]

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(VERSION)
      .then((c) => c.addAll(SHELL))
      .catch(() => {})            // thiếu 1 file cũng không chặn cài đặt
      .then(() => self.skipWaiting())
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  )
})

const isLiveData = (url) =>
  /\/(api|live|abr|vod|records|media)\//.test(url.pathname) ||
  url.pathname === '/stat' ||
  url.pathname === '/stat.xml' ||
  url.pathname.startsWith('/control') ||
  /\.(m3u8|ts|m4s|mp4|flv)$/.test(url.pathname)

self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.method !== 'GET') return

  const url = new URL(req.url)
  if (url.origin !== self.location.origin) return   // CDN/ngoài: để trình duyệt lo

  // ---- dữ liệu thời gian thực: luôn lấy mạng ----
  if (isLiveData(url)) {
    event.respondWith(fetch(req).catch(() => caches.match(req)))
    return
  }

  // ---- vỏ ứng dụng ----
  event.respondWith(
    caches.match(req).then((hit) => {
      const fetchAndUpdate = fetch(req).then((res) => {
        if (res && res.ok) {
          const copy = res.clone()
          caches.open(VERSION).then((c) => c.put(req, copy)).catch(() => {})
        }
        return res
      }).catch(() => hit)
      return hit || fetchAndUpdate
    })
  )
})
