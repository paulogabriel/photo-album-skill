# Photo Album

A private web album for your home network. Point it at a folder of photos and videos and browse them on a TV, phone, tablet or computer connected to the same Wi-Fi. Nothing is uploaded, and your files are never changed.

- Three themes: **Cinema** (rows with a large highlight), **Columns** (column view with a preview pane) and **Explorer** (icons or details)
- Full screen player with slideshow (1x, 2x, 3x), thumbnail strip and video playback
- Works with a TV remote, mouse, keyboard and touch
- English and Portuguese (Brazil)

## Requirements

macOS, Python 3.9+, [Pillow](https://pypi.org/project/pillow/) and [ffmpeg](https://ffmpeg.org) (for videos).

## Use as a Claude Code skill

Clone this repository into your skills folder (the [GitHub CLI](https://cli.github.com) handles sign-in while the repository is private):

```bash
gh repo clone paulogabriel/photo-album-skill ~/.claude/skills/photo-album
```

Then start a new Claude Code session and ask it to share your photo folder on your network.

## Use by hand

```bash
python3 scripts/server.py
```

The first time, a window asks which folder has your photos, and the choice is remembered. Use `--choose` to pick another, or give the folder on the command line.

Open the address it prints. The password is in the file it mentions.

To try it with artificial pictures:

```bash
python3 scripts/demo.py /tmp/album-demo
python3 scripts/server.py /tmp/album-demo
```

## Privacy and security

Meant for a home network you trust.

- A password is on by default. Five wrong tries from one device (30 in total) block new logins for 15 minutes. A hostile device on your network could use this to delay new sign-ins; devices already signed in keep working.
- Only addresses from the local network are answered.
- The server only reads your files and does not follow links that lead outside the chosen folder.
- **Traffic is plain HTTP.** Someone able to intercept your Wi-Fi could see the password and the photos, so do not use it on public or shared networks, and never expose it to the internet.
- Everything in the chosen folder is visible after login, including PDFs.
- Photos and videos are opened by Pillow, ffmpeg and macOS. Keep them updated (Pillow 12.2.0 or later), so that a booby-trapped file cannot use an old flaw.
- To sign every device out, delete `session.key` in `~/.photo-album/<id>/` and restart.

## License

MIT. The bundled Hanken Grotesk font is under the SIL Open Font License (`assets/OFL.txt`).
