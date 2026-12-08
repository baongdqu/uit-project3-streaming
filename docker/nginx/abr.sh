#!/bin/sh
# =====================================================================
#  abr.sh — sinh 1 rendition HLS cho luồng live, dùng cấu hình runtime
#
#  Được gọi bởi nginx-rtmp `exec_push` (nginx KHÔNG hiểu dấu nháy khi tách
#  tham số, nên mọi thứ phức tạp phải nằm trong script).
#
#  Cách dùng:  abr.sh <slot>
#    slot = 1..4  → lấy phần tử thứ <slot> trong LADDER của encoder.conf
#    Slot vượt quá số rendition đang cấu hình → thoát ngay (exit 0).
#
#  Nhờ vậy người dùng có thể ĐỔI số rendition / độ phân giải / bitrate /
#  chuẩn nén lúc chạy, không cần sửa nginx.conf.
# =====================================================================
set -e

SLOT="${1:-1}"
CONF="/etc/nginx/streaming/encoder.conf"

# ---- cấu hình mặc định (nếu file chưa có, hoặc thiếu khoá) --------------
VCODEC=libx264
ACODEC=aac
PRESET=ultrafast
PROFILE=main
TUNE=zerolatency
SEGMENT_TYPE=mpegts
GOP=60
LADDER="1080:3000k:3300k:6000k:128k 720:1500k:1650k:3000k:96k 360:600k:660k:1200k:64k"

# ---- nạp cấu hình người dùng đã lưu ------------------------------------
if [ -f "$CONF" ]; then
    # shellcheck disable=SC1090
    . "$CONF" 2>/dev/null || true
fi

# ---- chọn rendition theo slot ------------------------------------------
CHOSEN=""
i=0
for entry in $LADDER; do
    i=$((i + 1))
    if [ "$i" -eq "$SLOT" ]; then
        CHOSEN="$entry"
        break
    fi
done

if [ -z "$CHOSEN" ]; then
    # Không có rendition cho slot này (người dùng giảm số mức chất lượng)
    exit 0
fi

OLDIFS="$IFS"
IFS=':'
# shellcheck disable=SC2086
set -- $CHOSEN
IFS="$OLDIFS"

H="$1"
VBITRATE="$2"
MAXRATE="$3"
BUFSIZE="$4"
ABITRATE="$5"

[ -z "$H" ] && exit 0
[ -z "$VBITRATE" ] && VBITRATE="1500k"
[ -z "$MAXRATE" ] && MAXRATE="1650k"
[ -z "$BUFSIZE" ] && BUFSIZE="3000k"
[ -z "$ABITRATE" ] && ABITRATE="96k"

NAME="${NAME:-stream}"
OUT="/var/hls/abr/${H}"
mkdir -p "$OUT"

# ---- tham số theo chuẩn nén -------------------------------------------
case "$VCODEC" in
    libx265)
        VOPTS="-c:v libx265 -preset $PRESET -x265-params log-level=error:pools=1 -tag:v hvc1"
        ;;
    libvpx-vp9)
        # VP9 trong HLS bắt buộc fMP4
        SEGMENT_TYPE=fmp4
        VOPTS="-c:v libvpx-vp9 -deadline realtime -cpu-used 5 -row-mt 1 -b:v $VBITRATE"
        ;;
    libaom-av1)
        SEGMENT_TYPE=fmp4
        VOPTS="-c:v libaom-av1 -cpu-used 8 -row-mt 1 -b:v $VBITRATE"
        ;;
    *)
        # libx264 (mặc định) — thêm tune/profile cho H.264
        VOPTS="-c:v libx264 -preset $PRESET -tune $TUNE -profile:v $PROFILE"
        ;;
esac

case "$ACODEC" in
    copy)
        AOPTS="-c:a copy"
        ;;
    libopus)
        SEGMENT_TYPE=fmp4
        AOPTS="-c:a libopus -b:a $ABITRATE -ar 48000"
        ;;
    libmp3lame)
        AOPTS="-c:a libmp3lame -b:a $ABITRATE -ar 44100"
        ;;
    *)
        AOPTS="-c:a aac -b:a $ABITRATE -ar 44100"
        ;;
esac

# ---- đóng gói HLS ------------------------------------------------------
if [ "$SEGMENT_TYPE" = "fmp4" ]; then
    HLSOPTS="-hls_segment_type fmp4 \
        -hls_fmp4_init_filename init.mp4 \
        -hls_segment_filename $OUT/seg_%05d.m4s"
else
    HLSOPTS="-hls_segment_type mpegts \
        -hls_segment_filename $OUT/seg_%05d.ts"
fi

# Dọn segment cũ khác định dạng khi người dùng đổi TS ↔ fMP4
rm -f "$OUT"/seg_*.ts "$OUT"/seg_*.m4s "$OUT"/init.mp4 2>/dev/null || true

exec ffmpeg -hide_banner -loglevel warning -nostdin \
    -i "rtmp://127.0.0.1:1935/live/${NAME}" \
    -vf "scale=-2:'min(${H},ih)'" \
    $VOPTS -pix_fmt yuv420p \
    -b:v "$VBITRATE" -maxrate "$MAXRATE" -bufsize "$BUFSIZE" \
    -g "$GOP" -keyint_min "$GOP" -sc_threshold 0 \
    $AOPTS \
    -f hls -hls_time 2 -hls_list_size 6 \
    -hls_flags delete_segments+independent_segments \
    $HLSOPTS \
    "$OUT/index.m3u8"
