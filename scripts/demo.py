#!/usr/bin/env python3
"""Creates a folder of artificial pictures (and short videos) to try the album."""
import colorsys
import random
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ALBUMS = {"Trips/Mountains": 8, "Trips/Seaside": 8, "Garden": 10, "Shapes": 6}


def picture(path, seed):
    rnd = random.Random(seed)
    w, h = rnd.choice([(1600, 1200), (1200, 1600)])
    color = lambda hue, light: tuple(int(c * 255) for c in colorsys.hls_to_rgb(hue % 1, light, .55))
    hue = rnd.random()
    im = Image.new("RGB", (w, h), color(hue, .75))
    draw = ImageDraw.Draw(im)
    draw.ellipse([w * .65, h * .1, w * .85, h * .1 + w * .2], fill=color(hue + .1, .6))
    for layer in range(3):
        base = h * (.55 + layer * .15)
        points = [(0, h)] + [(x, base + rnd.uniform(-h * .12, h * .12)) for x in range(0, w + 200, 200)] + [(w, h)]
        draw.polygon(points, fill=color(hue + .3 + layer * .05, .5 - layer * .12))
    im.save(path, quality=88)


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: demo.py OUTPUT_FOLDER")
    root = Path(sys.argv[1]).expanduser()
    if root.exists() and any(root.iterdir()):
        raise SystemExit(f"Folder is not empty: {root}")
    n = 0
    for album, amount in ALBUMS.items():
        folder = root / album
        folder.mkdir(parents=True, exist_ok=True)
        for i in range(amount):
            n += 1
            picture(folder / f"2025{1 + n % 12:02d}{1 + n % 27:02d}_1200{i:02d}.jpg", n)
    if shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30",
                        "-t", "4", "-pix_fmt", "yuv420p", str(root / "Garden" / "20250601_130000.mp4")], check=True)
    print(f"Demo pictures in {root}")


if __name__ == "__main__":
    main()
