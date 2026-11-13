import glob
from collections import Counter
from PIL import Image

rows = []
for p in glob.glob("fle/*/*.jpg"):
    try:
        with Image.open(p) as im:
            rows.append((p, im.size))
    except Exception as e:
        rows.append((p, ("err", str(e))))

ws = Counter(w for _, (w, h) in rows if isinstance(w, int))
print("total", len(rows))
print("top widths", ws.most_common(8))
tall = [(p, s) for p, s in rows if isinstance(s[0], int) and s[1] / s[0] > 0.6]
print("aspect>0.6 (многострочные/с рисунком):", len(tall))
for p, s in tall[:10]:
    print("  ", p, s)