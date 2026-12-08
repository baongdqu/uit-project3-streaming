@echo off
REM =====================================================================
REM  start.bat — Khởi động hệ thống streaming trên Windows (1 click)
REM =====================================================================
setlocal

echo.
echo  ================================================
echo   HE THONG STREAMING - PROJECT 3 (UIT)
echo  ================================================
echo.

where docker >nul 2>&1
if errorlevel 1 (
  echo [X] Khong tim thay Docker. Hay cai Docker Desktop.
  pause
  exit /b 1
)

docker info >nul 2>&1
if errorlevel 1 (
  echo [!] Docker Desktop chua chay. Dang khoi dong...
  start "" "C:\Program Files\Docker\Docker\Docker Desktop.exe"
  echo     Cho Docker khoi dong (60s)...
  timeout /t 60 /nobreak >nul
)

echo [1/3] Build + khoi dong nginx-rtmp + control API...
docker compose up -d --build
if errorlevel 1 (
  echo [X] Build that bai. Xem log: docker compose logs
  pause
  exit /b 1
)

echo.
echo [2/3] Cho cac service healthy...
timeout /t 15 /nobreak >nul
docker compose ps

echo.
echo [3/3] Tao video VOD mau + convert HLS...
docker compose exec -T streaming sh -c ^
  "ffmpeg -hide_banner -loglevel error -y -f lavfi -i testsrc2=size=1280x720:rate=25 -f lavfi -i sine=frequency=440 -t 30 -c:v libx264 -preset veryfast -pix_fmt yuv420p -b:v 1500k -c:a aac -b:a 128k /var/media/vod/sample.mp4 && mkdir -p /var/hls/vod/sample && ffmpeg -hide_banner -loglevel error -y -i /var/media/vod/sample.mp4 -profile:v baseline -level 3.0 -s 720x400 -start_number 0 -hls_time 6 -hls_list_size 0 -strict -2 -hls_segment_filename /var/hls/vod/sample/seg_%05d.ts -f hls /var/hls/vod/sample/index.m3u8"

echo.
echo  ================================================
echo   [OK] HE THONG DA SAN SANG
echo  ================================================
echo.
echo   Web player   : http://localhost/
echo   Thong ke     : http://localhost/stat
echo   API docs     : http://localhost/api/docs
echo   RTMP ingest  : rtmp://localhost:1935/live/stream
echo.
echo   Bat nguon live demo:
echo     py -3 scripts\demo_source.py testsrc
echo   Hoac dung OBS voi Server: rtmp://localhost:1935/live
echo                            Stream Key: stream
echo.
echo   Kiem tra 12 chuc nang:
echo     py -3 scripts\verify.py
echo.

start "" http://localhost/
pause
