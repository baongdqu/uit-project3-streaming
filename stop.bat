@echo off
REM =====================================================================
REM  stop.bat — Dừng hệ thống streaming
REM =====================================================================
echo Dung cac container...
docker compose --profile demo down
echo.
echo [OK] Da dung. Du lieu van con trong volume (streaming-media, streaming-hls).
echo      Muon xoa sach: docker compose --profile demo down -v
pause
