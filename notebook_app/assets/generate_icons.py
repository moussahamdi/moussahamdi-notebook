"""
Generate crisp zero-radius architectural Emerald & Gold application icons for
MOUSSAHAMDI Notebook 1.0.0 Gold (`icon.png`, `icon.ico`, `icon.svg`).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ASSETS_DIR = Path(__file__).resolve().parent


def _draw_icon(size: int) -> Image.Image:
    """Draws a sharp zero-radius architectural Emerald + Gold Sticky Note emblem."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Colors from Emerald + Gold palette (high contrast, architectural sharp edges)
    emerald_dark = (6, 90, 66, 255)      # #065A42
    emerald = (10, 116, 86, 255)         # #0A7456
    gold = (245, 182, 63, 255)           # #F5B63F
    gold_deep = (180, 120, 16, 255)      # #B47810
    paper = (255, 251, 234, 255)         # #FFFBEA (sticky note paper)
    ink = (18, 35, 27, 255)              # #12231B

    pad = max(1, size // 16)
    # Outer emerald frame (0px sharp corners)
    d.rectangle([pad, pad, size - pad - 1, size - pad - 1], fill=emerald, outline=emerald_dark, width=max(1, size // 32))

    # Top gold accent bar ("Gold Edition" stripe)
    bar_h = max(3, size // 6)
    d.rectangle([pad, pad, size - pad - 1, pad + bar_h], fill=gold)

    # Inner sticky-note sheet
    m = max(2, size // 6)
    sheet_top = pad + bar_h + max(2, size // 18)
    sheet_bot = size - m
    d.rectangle([m, sheet_top, size - m - 1, sheet_bot], fill=paper, outline=gold_deep, width=max(1, size // 64))

    # Sharp folded corner accent (bottom-right)
    fold = max(4, size // 6)
    x2, y2 = size - m - 1, sheet_bot
    d.polygon([(x2 - fold, y2), (x2, y2 - fold), (x2, y2)], fill=emerald_dark)
    d.polygon([(x2 - fold, y2), (x2 - fold, y2 - fold), (x2, y2 - fold)], fill=gold)

    # Crisp note lines (representing direct sticky-note text)
    if size >= 24:
        lx1 = m + max(3, size // 10)
        lx2 = size - m - max(3, size // 10)
        lh = max(2, size // 28)
        step = max(4, (sheet_bot - sheet_top) // 5)
        for idx in range(3):
            ly = sheet_top + step * (idx + 1)
            end_x = lx2 if idx < 2 else lx1 + int((lx2 - lx1) * 0.62)
            if ly + lh < sheet_bot - fold // 2:
                d.rectangle([lx1, ly, end_x, ly + lh], fill=ink if idx == 0 else emerald)

    return img


def generate_all() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    # 512x512 master PNG (Linux / macOS iconset / web)
    master = _draw_icon(512)
    master.save(ASSETS_DIR / "icon.png", format="PNG")

    # Multi-size Windows ICO (16, 24, 32, 48, 64, 128, 256)
    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    master.save(ASSETS_DIR / "icon.ico", format="ICO", sizes=ico_sizes)

    # Scalable SVG for Linux .desktop / HiDPI / Website download card
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <rect x="32" y="32" width="448" height="448" fill="#0A7456" stroke="#065A42" stroke-width="16"/>
  <rect x="32" y="32" width="448" height="84" fill="#F5B63F"/>
  <rect x="86" y="144" width="340" height="282" fill="#FFFBEA" stroke="#B47810" stroke-width="8"/>
  <rect x="132" y="198" width="248" height="20" fill="#12231B"/>
  <rect x="132" y="254" width="248" height="18" fill="#0A7456"/>
  <rect x="132" y="310" width="160" height="18" fill="#0A7456"/>
  <polygon points="342,426 426,342 426,426" fill="#065A42"/>
  <polygon points="342,426 342,342 426,342" fill="#F5B63F"/>
</svg>
"""
    (ASSETS_DIR / "icon.svg").write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    generate_all()
    print(f"Icons generated in {ASSETS_DIR}")
