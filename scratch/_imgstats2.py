import glob
from collections import Counter
from PIL import Image

hs = Counter()
n = 0
for p in glob.glob("fle/*/*.jpg"):
    try:
        with Image.open(p) as im:
            w, h = im.size
    except Exception:
        continue
    if w == 640:
        n += 1
        hs[h // 20 * 20] += 1
print("640-wide:", n)
for k in sorted(hs):
    print(k, hs[k])