#!/bin/zsh
# rec.sh start <name> | stop <name>: record the whole screen (Chrome is full screen) losslessly
# enough to crop later. process.py turns a raw take into a 1920x1080 clip.
dir=${0:A:h}/../raw
case "$1" in
  start)
    nohup ffmpeg -hide_banner -loglevel error -y -f avfoundation -capture_cursor 1 -framerate 30 \
      -i "Capture screen 0:none" -c:v h264_videotoolbox -b:v 40M -pix_fmt yuv420p "$dir/$2.mp4" \
      < /dev/null > "$dir/$2.log" 2>&1 &
    echo $! > "$dir/$2.pid"; python3 -c 'import time;print(time.time())' > "$dir/$2.start"
    echo "recording $2";;
  stop)
    kill -INT $(cat "$dir/$2.pid"); sleep 2
    ffprobe -v error -show_entries format=duration -of csv=p=0 "$dir/$2.mp4";;
esac
