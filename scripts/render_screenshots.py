"""Render a captured terminal session (plain text) as a PNG screenshot.

Input files are verbatim captures of real CLI runs (stdout + the command
line, saved with `tee`) — nothing here invents or edits the output text.
The only transformations are line-wrapping at the terminal width and a
monospace font, i.e. what a terminal emulator does when it draws the same
text. Regenerate after any CLI change:

    python scripts/render_screenshots.py
"""

from __future__ import annotations

import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"

BG = (13, 17, 23)        # GitHub-dark-ish terminal background
FG = (201, 209, 217)     # default text
GREEN = (63, 185, 80)    # prompt / command line
MUTED = (139, 148, 158)  # stderr NOTE line
AMBER = (210, 153, 34)   # verdict line
PAD = 28
FONT_SIZE = 15
LINE_H = 22
COLS = 112  # wide enough that real tick lines don't wrap mid-path

# (capture file, output png, title bar)
SHOTS = [
    ("/tmp/cap-bonk.txt", "01-dd-bonk.png", "dd BONK — live public-mode memo"),
    ("/tmp/cap-jup.txt", "02-dd-jup.png", "dd JUP — live public-mode memo"),
    ("/tmp/cap-watch.txt", "03-watch-mode.png", "dd --watch BONK — two ticks"),
]


def render(capture: Path, out: Path, title: str) -> None:
    text = capture.read_text(encoding="utf-8")
    lines: list[tuple[str, tuple[int, int, int], bool]] = []
    for raw in text.splitlines():
        if raw.startswith("$ "):
            lines.append((raw, GREEN, True))
        elif raw.startswith("NOTE:") or raw.startswith("--- stderr:"):
            lines.append((raw, MUTED, False))
        elif raw.startswith("**Verdict:") or raw.startswith("# Due-diligence"):
            lines.append((raw, AMBER, True))
        elif raw.startswith("[") and "score" in raw:
            lines.append((raw, AMBER, False))
        else:
            lines.append((raw, FG, False))
    # Wrap long lines at terminal width (a terminal would do the same).
    wrapped: list[tuple[str, tuple[int, int, int], bool]] = []
    for line, color, bold in lines:
        if len(line) <= COLS:
            wrapped.append((line, color, bold))
        else:
            for chunk in textwrap.wrap(
                line, width=COLS, expand_tabs=True, replace_whitespace=False,
                drop_whitespace=False, break_long_words=False,
                break_on_hyphens=False,
            ) or [""]:
                wrapped.append((chunk, color, bold))

    font = ImageFont.truetype(FONT, FONT_SIZE)
    font_b = ImageFont.truetype(FONT_BOLD, FONT_SIZE)
    char_w = ImageDraw.Draw(Image.new("RGB", (10, 10))).textlength("M", font=font)
    width = int(PAD * 2 + char_w * COLS)
    title_h = 46
    height = title_h + PAD + len(wrapped) * LINE_H + PAD
    img = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(img)
    # Title bar: traffic-light dots + title.
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        draw.ellipse([PAD + i * 22, 17, PAD + i * 22 + 12, 29], fill=c)
    draw.text((PAD + 80, 15), title, font=font_b, fill=MUTED)
    draw.line([(0, title_h - 8), (width, title_h - 8)], fill=(33, 38, 45))
    y = title_h + 6
    for line, color, bold in wrapped:
        draw.text((PAD, y), line, font=font_b if bold else font, fill=color)
        y += LINE_H
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    print(f"wrote {out} ({img.size[0]}x{img.size[1]}, {len(wrapped)} lines)")


def main() -> None:
    for capture, png, title in SHOTS:
        path = Path(capture)
        if not path.exists():
            print(f"SKIP {png}: capture {capture} not found — run the CLI first")
            continue
        render(path, OUT / png, title)


if __name__ == "__main__":
    main()
