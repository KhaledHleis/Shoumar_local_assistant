#!/bin/bash
URL="http://stream.srg-ssr.ch/srgssr/rsj/mp3/128"
DURATION="${DURATION:-30m}"
START=0.05   # starting volume
END=0.30     # final volume (1.00 = max)

wpctl set-volume @DEFAULT_AUDIO_SINK@ $START
timeout "$DURATION" mpv --no-video --really-quiet --volume=100 "$URL" &
PID=$!

# fade in over about one minute
for i in $(seq 1 30); do
  sleep 2
  wpctl set-volume @DEFAULT_AUDIO_SINK@ "$(awk "BEGIN{print $START+($END-$START)*$i/30}")"
done

wait $PID
