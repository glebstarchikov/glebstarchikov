"""Draw the turning Earth at the top of the profile, in text characters.

python scripts/earth.py

Needs ffmpeg and Pillow. It reads art/earth.mp4 (NASA's "Blue Marble rotating",
public domain, cropped to the top of the globe for glebstarchikov.nl) and writes
assets/earth-light.svg and assets/earth-dark.svg. It draws the clip the way
glebstarchikov.nl does (src/scripts/ascii-video.ts there): bright parts become
dense characters, black stays empty, and the ink comes from one blue palette,
never from the video.

The pictures are SVG with real characters in them, not a GIF: characters stay
sharp at any size, and GitHub sends the file compressed. A GIF as sharp was 8 MB.
Each frame is a group of text rows, and a CSS animation shows one group at a
time. GitHub shows SVG animations in a README, as it did for the old header.
"""
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
CLIP = ROOT / "art" / "earth.mp4"

RAMP = ".':;!i+*lt1jfxnuvzXYUJCQ0OZmwqpdbkhao#MW&8%B@"
FLOOR = 0.1  # brightness under this stays empty
BANDS = 4  # the ink goes from light to deep in this many steps, densest characters deepest

# The inks are the site's. The background stays see-through, so the Earth sits on
# GitHub's own page in either theme.
THEMES = {
    "light": {"light": (96, 140, 235), "deep": (12, 34, 128)},
    "dark": {"light": (57, 94, 185), "deep": (194, 214, 254)},
}

WIDTH = 840  # about the width of GitHub's README column on a desktop
SIZE = 6  # character size, as on the site
CW, LH = SIZE * 0.6, SIZE * 1.1  # a monospace character's width, and the line height
FPS = 5  # the clip is 10 frames a second; every second frame is enough for characters
FONT = "ui-monospace,SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono',monospace"

# The globe spans x 209 to 750 of the 960px clip. Cut to it, with a little room either
# side, so the Earth fills the README's width instead of a third of it.
CROP = "crop=600:174:180:0"


def frames(tmp):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(CLIP), "-vf", f"{CROP},fps={FPS}",
                    f"{tmp}/%04d.png"], check=True)
    return sorted(Path(tmp).glob("*.png"))


def grid(path, cols, rows):
    """Each cell as its band (0 to BANDS - 1) and character, or None when it stays empty."""
    px = Image.open(path).convert("RGB").resize((cols, rows), Image.BOX).load()
    last = len(RAMP) - 1
    out = []
    for r in range(rows):
        row = []
        for c in range(cols):
            b = max(px[c, r]) / 255  # the strongest channel, so a deep blue sea still counts as lit
            if b < FLOOR:
                row.append(None)
                continue
            k = (b - FLOOR) / (1 - FLOOR)  # 0 for the faintest character, 1 for the densest
            row.append((min(BANDS - 1, int(k * BANDS)), RAMP[min(last, int(k * (last + 1)))]))
        out.append(row)
    return out


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;")


def frame_svg(cells):
    """One frame: per row and band, the characters of that band, with the others as spaces."""
    out = []
    for r, row in enumerate(cells):
        for band in range(BANDS):
            line = "".join(cell[1] if cell and cell[0] == band else " " for cell in row)
            first = len(line) - len(line.lstrip())
            text = line.strip()
            if not text:
                continue
            # textLength pins every row to the same grid, whatever monospace font the
            # visitor's system has.
            out.append(f'<text class="b{band}" x="{first * CW:.1f}" y="{(r + 1) * LH - 1.2:.1f}" '
                       f'textLength="{len(text) * CW:.1f}">{esc(text)}</text>')
    return "".join(out)


def build(files, theme):
    t = THEMES[theme]
    fw, fh = Image.open(files[0]).size
    height = round(WIDTH * fh / fw)
    cols, rows = int(WIDTH // CW) + 1, int(height // LH) + 1
    n = len(files)
    period = n / FPS
    inks = []
    for band in range(BANDS):
        k = (band + 0.5) / BANDS
        inks.append("#%02x%02x%02x" % tuple(round(t["light"][i] + (t["deep"][i] - t["light"][i]) * k) for i in range(3)))
    style = (
        f"text{{font-family:{FONT};font-size:{SIZE}px;font-weight:700;white-space:pre}}"
        + "".join(f".b{i}{{fill:{ink}}}" for i, ink in enumerate(inks))
        # Every frame is hidden but for its own slot of the loop.
        + f".f{{opacity:0;animation:s {period:g}s step-end infinite}}"
        + f"@keyframes s{{0%{{opacity:1}}{100 / n:.4f}%{{opacity:0}}}}"
        # Without motion, the first frame stays.
        + "@media (prefers-reduced-motion:reduce){.f{animation:none}.f0{opacity:1}}"
    )
    body = "".join(
        f'<g class="f{" f0" if i == 0 else ""}" style="animation-delay:{i / FPS:g}s">{frame_svg(grid(f, cols, rows))}</g>'
        for i, f in enumerate(files))
    title = "The top of the Earth, turning slowly, drawn in blue text characters"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" '
           f'viewBox="0 0 {WIDTH} {height}" role="img" aria-label="{title}"><title>{title}</title>'
           f'<style>{style}</style>{body}</svg>\n')
    path = ROOT / "assets" / f"earth-{theme}.svg"
    path.write_text(svg)
    print(f"{path.name}: {n} frames, {cols}x{rows} characters, {len(svg) / 1e6:.1f} MB")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        files = frames(tmp)
        for theme in THEMES:
            build(files, theme)


if __name__ == "__main__":
    main()
