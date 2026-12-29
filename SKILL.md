---
name: photo-album
description: Turn a folder of photos and videos into a private, read-only web album for the local Wi-Fi (TV, phone, tablet, computer), with slideshow, three themes and English or Portuguese. Use when someone wants to browse their photos on a TV or other devices at home without uploading them anywhere. macOS only.
---

# Photo Album

Serves a photo folder on the local network. Nothing is uploaded and originals are never modified.

Reply in the user's language.

## Steps

1. **Do not choose the folder for the user.** The album asks for it with the macOS folder picker the first time it opens. Pass a folder to the script only if the user names one in this conversation; never take it from memory or the current directory, and do not list or open the photos.
2. **Check requirements** (macOS):
   - `python3 --version` (3.9 or newer)
   - `python3 -c "import PIL; print(PIL.__version__)"`; if it fails or is older than 12.2.0, offer `python3 -m pip install --user --upgrade Pillow`
   - `command -v ffmpeg ffprobe`; if missing, offer `brew install ffmpeg`. Without it photos work, videos do not.

   Ask before installing anything.
3. **Create the launcher** (`<skill-dir>` is the folder that holds this file):

   ```bash
   "<skill-dir>/scripts/make_launcher.sh"
   ```

   It writes `Photo Album.command` to the Desktop. Ask before running `open` on it: a Terminal window starts the server and shows the address and the password file.
4. **Tell the user** to pick the photo folder in the window that appears, then to open the address on a device connected to the same Wi-Fi. macOS may ask to allow incoming connections.

## Options

`python3 scripts/server.py [FOLDER] [--choose] [--port 8080] [--no-password]`

- Without FOLDER, the last choice is used (`~/.photo-album/folder.txt`). `--choose` picks another; the launcher passes it on: `sh ~/Desktop/'Photo Album.command' --choose`.

- An 8-digit password is created on first run. Keep it on; only use `--no-password` if the user asks, after saying that anyone on the network could then see the photos.
- Thumbnails, converted videos and the password are stored in `~/.photo-album/`, never inside the photo folder. Deleting that folder resets everything.

## Troubleshooting

- **The page does not open on another device:** check both are on the same network (guest networks often block this), and that the Mac's IP has not changed.
- **A video does not play:** ffmpeg converts it on first play; wait for "Preparing video" to finish.
- **Stop:** press Ctrl+C in the Terminal window or close it.
