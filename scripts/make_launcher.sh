#!/bin/sh
# Writes "Photo Album.command" to the Desktop: double-click it to start the album.
set -eu
[ $# -ge 1 ] && [ -d "$1" ] || { echo "usage: make_launcher.sh PHOTO_FOLDER [OUTPUT_DIR]" >&2; exit 1; }
folder=$(cd "$1" && pwd)
server=$(cd "$(dirname "$0")" && pwd)/server.py
python=$(command -v python3)
out="${2:-$HOME/Desktop}/Photo Album.command"
quote() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"; }
{
  echo '#!/bin/sh'
  echo "PATH=$(quote "$PATH"); export PATH"
  echo "# caffeinate keeps the Mac awake while the album is running"
  echo "exec caffeinate -is $(quote "$python") $(quote "$server") $(quote "$folder")"
} > "$out"
chmod +x "$out"
echo "Created: $out"
