# -*- coding: utf-8 -*-
import os
import sys
from PIL import Image

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
DST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "preview")
os.makedirs(DST, exist_ok=True)

width = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
for f in sorted(os.listdir(SRC)):
    if not f.lower().endswith(".png"):
        continue
    im = Image.open(os.path.join(SRC, f))
    h = int(im.height * width / im.width)
    im.resize((width, h), Image.LANCZOS).save(os.path.join(DST, f))
    print(f, im.size, "->", (width, h))
