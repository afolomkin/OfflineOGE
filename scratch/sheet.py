# -*- coding: utf-8 -*-
"""Контактный лист: сетка уменьшенных скриншотов для быстрой проверки."""
import os
import sys
from PIL import Image, ImageDraw

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
prefix = sys.argv[1] if len(sys.argv) > 1 else ""
cols = int(sys.argv[2]) if len(sys.argv) > 2 else 3
thumb_w = int(sys.argv[3]) if len(sys.argv) > 3 else 620

files = [f for f in sorted(os.listdir(SRC)) if f.startswith(prefix) and f.endswith(".png")]
if not files:
    raise SystemExit("no files")

thumbs = []
for f in files:
    im = Image.open(os.path.join(SRC, f)).convert("RGB")
    h = int(im.height * thumb_w / im.width)
    thumbs.append((f, im.resize((thumb_w, h), Image.LANCZOS)))

rows = (len(thumbs) + cols - 1) // cols
cell_h = max(t.height for _, t in thumbs) + 22
sheet = Image.new("RGB", (cols * (thumb_w + 8), rows * cell_h), "white")
d = ImageDraw.Draw(sheet)
for i, (name, t) in enumerate(thumbs):
    x = (i % cols) * (thumb_w + 8)
    y = (i // cols) * cell_h
    sheet.paste(t, (x, y + 18))
    d.text((x + 4, y + 3), name, fill="black")

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "preview", f"sheet_{prefix or 'all'}.png")
sheet.save(out)
print(out, sheet.size)
