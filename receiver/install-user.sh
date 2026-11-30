#!/bin/sh
set -eu
if [ "$(id -u)" = 0 ]; then
    echo "Run this as the Linux account that owns the touch session." >&2
    exit 1
fi
cd "$(dirname "$0")"
dest="$HOME/.local/share/acer-screen"
config="$HOME/.config/acer-screen"
install -d -m 700 "$dest" "$config"
for file in receiver.py edge.py content_press.py control.py openbox.xml; do
    install -m 644 "$file" "$dest/$file"
done
for file in acer-screenctl moonlight session start-seat; do
    install -m 755 "$file" "$dest/$file"
done
if [ ! -e "$config/settings.json" ]; then
    install -m 600 settings.example.json "$config/settings.json"
fi
