#!/bin/sh
# Writes "Photo Album.command" to the Desktop: double-click it to start the album.
# Without PHOTO_FOLDER, the album asks for the folder the first time and remembers it.
set -eu
folder=""
if [ -n "${1:-}" ]; then
  [ -d "$1" ] || { echo "usage: make_launcher.sh [PHOTO_FOLDER [OUTPUT_DIR]]" >&2; exit 1; }
  folder=$(cd "$1" && pwd)
fi
server=$(cd "$(dirname "$0")" && pwd)/server.py
python=$(command -v python3)
# a Mac often has several Pythons: the launcher must use one that has Pillow
"$python" -c 'import PIL' 2>/dev/null || {
  echo "$python has no Pillow. Install it with: $python -m pip install --user Pillow" >&2; exit 1; }
out="${2:-$HOME/Desktop}/Photo Album.command"
# only what the server needs, not the whole PATH of whoever runs this script
path="/usr/bin:/bin:/usr/sbin:/sbin"
for tool in ffprobe ffmpeg; do
  found=$(command -v "$tool") && path="$(dirname "$found"):$path"
done
quote() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; }
{
  printf '%s\n' '#!/bin/sh' \
    "PATH=$(quote "$path"); export PATH" \
    "# caffeinate keeps the Mac awake while the album is running" \
    "exec caffeinate -is $(quote "$python") $(quote "$server")${folder:+ $(quote "$folder")} \"\$@\""
} > "$out"
chmod +x "$out"
echo "Created: $out"
