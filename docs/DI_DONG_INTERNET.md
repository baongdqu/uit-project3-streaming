# 📱 Kết nối từ điện thoại & mở server ra internet

Tài liệu này hướng dẫn **client di động** (điện thoại/tablet) kết nối tới hệ
thống streaming, và cách **mở server ra internet** để xem hoặc phát từ xa.

---

## 1️⃣ Ba cách kết nối

| Cách | Ai dùng được | Cần gì | Độ ổn định |
|---|---|---|---|
| **A. LAN (cùng Wi-Fi)** | máy trong cùng mạng | IP máy chủ | ⭐⭐⭐ ổn định nhất |
| **B. Internet qua ngrok** | bất kỳ đâu có 4G/Wi-Fi | chạy `manage.py public` | ⭐⭐ link đổi mỗi lần chạy |
| **C. Cài thành app (PWA)** | như B | HTTPS (ngrok) hoặc LAN | ⭐⭐⭐ có icon ngoài màn hình |

---

## 2️⃣ Cách A — Cùng Wi-Fi (khuyến nghị khi ở nhà)

**Bước 1.** Tìm IP máy chủ:

```powershell
Get-NetIPAddress -AddressFamily IPv4 |
  Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254*' } |
  Select-Object IPAddress, InterfaceAlias
```

Ví dụ kết quả: `10.45.65.144  Wi-Fi Network`

**Bước 2.** Trên điện thoại (cùng Wi-Fi), mở:

```
http://10.45.65.144/
```

**Bước 3.** (tuỳ chọn) Quét QR: mở `http://10.45.65.144/qr.html` trên máy tính,
bấm **🏠 Dùng IP LAN** rồi quét bằng Camera điện thoại.

> ⚠️ Windows Firewall có thể chặn cổng 80 lần đầu. Nếu vậy, cho phép Docker
> Desktop trong hộp thoại firewall, hoặc chạy (quyền admin):
> `New-NetFirewallRule -DisplayName "Streaming HTTP" -Direction Inbound -LocalPort 80 -Protocol TCP -Action Allow`

---

## 3️⃣ Cách B — Mở ra internet bằng ngrok

### Chạy

```bash
py -3 scripts/manage.py public
```

Kết quả mẫu:

```
✅ ĐÃ MỞ RA INTERNET

  🌐 Web (điện thoại/4G) : https://73a1-113-161-34-227.ngrok-free.app/
  📡 RTMP (OBS/Larix)    : tcp://0.tcp.ap.ngrok.io:22439/live/<ten>
     ví dụ publish       : ffmpeg ... -f flv tcp://0.tcp.ap.ngrok.io:22439/live/remote

  📱 Trang QR để quét bằng điện thoại:
     https://73a1-113-161-34-227.ngrok-free.app/qr.html
```

Lệnh này mở **2 tunnel** (khai báo trong `deploy/ngrok.yml`):

| Tunnel | Nội bộ | Công khai | Dùng để |
|---|---|---|---|
| `web` | `localhost:80` | `https://…ngrok-free.app` | xem trên điện thoại / 4G |
| `rtmp` | `localhost:1935` | `tcp://0.tcp.ap.ngrok.io:PORT` | phát live từ xa |

### Kiểm chứng đã chạy

```bash
curl -s http://127.0.0.1:4040/api/tunnels
curl -sI https://<link-ngrok>/healthz
```

### Đã kiểm chứng thực tế trên máy này

| Kiểm tra | Kết quả |
|---|---|
| Web qua HTTPS công khai | `/` → **200**, `/api/status` → **200** |
| HLS live qua internet | `/live/stream/index.m3u8` → **200** |
| Manifest & service worker | `application/manifest+json`, `application/javascript` |
| **Phát RTMP từ ngoài internet** | đẩy `tcp://0.tcp.ap.ngrok.io:22439/live/remote` → server nhận `[live] remote 1280×720 H264` ✅ |

> ✅ Nghĩa là **điện thoại dùng 4G ở bất kỳ đâu** vừa xem được, vừa phát live được.

---

## 4️⃣ Cách C — Cài thành ứng dụng (PWA)

Hệ thống là **PWA** (Progressive Web App): cài được như app thật, có icon
ngoài màn hình, mở toàn màn hình, không cần lên store.

### Trên Android (Chrome)

1. Mở link hệ thống (LAN hoặc ngrok).
2. Bấm nút **📲 Cài app** trên thanh trên, **hoặc** menu **⋮** → **Install app**.
3. Icon 🎬 xuất hiện ngoài màn hình chính.

### Trên iPhone (Safari)

1. Mở link.
2. Bấm **Chia sẻ** ⬆️ → **Thêm vào MH chính** (Add to Home Screen).

### PWA có gì

| Thành phần | Tác dụng |
|---|---|
| `manifest.webmanifest` | tên, icon, màu, chế độ toàn màn hình |
| `sw.js` (service worker) | cache vỏ app → mở tức thì, chịu mạng chập chờn |
| Icon 192/512 + maskable | icon đẹp trên Android |
| Shortcut | giữ icon → chọn nhanh **Livestream** / **VOD** |

**Lưu ý kỹ thuật:** service worker **không cache** dữ liệu thời gian thực
(`.m3u8`, `.ts`, `.m4s`, `/api/*`, `/stat`) — nếu cache, player sẽ bị
“đứng hình” vì phát lại segment cũ.

---

## 5️⃣ Phát live từ điện thoại

### Trong LAN (ổn định nhất)

Dùng **Larix Broadcaster** (Android/iOS, miễn phí):

```
URL     : rtmp://10.45.65.144:1935/live
Tên luồng: cam1
```

### Từ ngoài internet (qua ngrok)

```
URL     : rtmp://0.tcp.ap.ngrok.io:22439/live
Tên luồng: cam1
```

Sau đó xem tại `https://<link-ngrok>/live/cam1/index.m3u8` hoặc tab Livestream.

> ⚠️ RTMP qua ngrok free bị giới hạn băng thông và độ ổn định; với buổi phát
> dài nên dùng LAN hoặc Cloudflare Tunnel có tên miền riêng.

---

## 6️⃣ Bảo mật & giới hạn (đọc trước khi chia sẻ link)

| Vấn đề | Chi tiết |
|---|---|
| **Ai có link đều xem được** | ngrok không yêu cầu đăng nhập. Đừng gửi link ra ngoài nhóm. |
| **Link đổi mỗi lần chạy** | bản free cấp domain ngẫu nhiên. Chạy lại `manage.py public` để lấy link mới. |
| **Giới hạn băng thông** | ngrok free ~1 kết nối đồng thời/giới hạn tốc độ, không phù hợp nhiều người xem. |
| **Server vẫn chạy khi tắt máy?** | Không. Máy tính phải bật và Docker đang chạy. |
| **Không dùng cho production** | Muốn thật: VPS + tên miền + Cloudflare/CDN + HTTPS + xác thực stream key. |

---

## 7️⃣ Xử lý sự cố

| Triệu chứng | Nguyên nhân & cách sửa |
|---|---|
| Điện thoại không mở được IP LAN | khác Wi-Fi, hoặc firewall chặn cổng 80 |
| `manage.py public` báo “not authenticated” | token ngrok hết hạn → `ngrok config add-authtoken <token>` |
| Link ngrok mở ra trang cảnh báo | bấm **Visit Site** (ngrok free chèn cảnh báo lần đầu) |
| Video không phát qua ngrok | kiểm tra `/live/...m3u8` bằng `curl`; mạng 4G yếu → hạ 360p |
| QR không hiện | thiếu `vendor/qrcode.min.js` → trang tự chuyển sang hiện link chữ |
| Muốn huỷ public | `Get-Process ngrok | Stop-Process` hoặc đóng terminal |

---

## 8️⃣ Tóm tắt nhanh

```bash
# Xem trên điện thoại cùng Wi-Fi
http://<IP-LAN>/

# Mở ra internet (web + RTMP)
py -3 scripts/manage.py public

# Cài thành app: mở link → 📲 Cài app (Android) / Chia sẻ → Thêm vào MH chính (iOS)
```
