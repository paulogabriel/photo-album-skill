# Photo Album

A private web album for your home network. Point it at a folder of photos and videos and browse them on a TV, phone, tablet or computer connected to the same Wi-Fi. Nothing is uploaded, and your files are never changed.

- Three themes: **Cinema** (rows with a large highlight), **Columns** (column view with a preview pane) and **Explorer** (icons or details)
- Full screen player with slideshow (1x, 2x, 3x), thumbnail strip and video playback
- Works with a TV remote, mouse, keyboard and touch
- English and Portuguese (Brazil)

## Requirements

macOS, Python 3.9+, [Pillow](https://pypi.org/project/pillow/) and [ffmpeg](https://ffmpeg.org) (for videos).

## Use as a Claude Code skill

Clone this repository into `~/.claude/skills/photo-album`, then ask Claude to share your photo folder on your network.

## Use by hand

```bash
python3 scripts/server.py ~/Pictures/MyPhotos
```

Open the address it prints. The password is in the file it mentions.

To try it with artificial pictures:

```bash
python3 scripts/demo.py /tmp/album-demo
python3 scripts/server.py /tmp/album-demo
```

## Privacy and security

Meant for a home network you trust. Traffic is plain HTTP, so do not expose it to the internet (no port forwarding). The password is on by default, the server only reads files, and it does not follow links that lead outside the chosen folder.

## License

MIT. The bundled Hanken Grotesk font is under the SIL Open Font License (`assets/OFL.txt`).
