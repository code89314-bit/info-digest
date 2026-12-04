"""Used for the taxane cover (2026-12-04): run cover_outpaint.py first, then this. The old title label box
(500..642 y, <=310 x, source coords) and the paper sample (560..900, 600..668) are for that picture; adjust for others.

Clean the outpainted margin: rebuild its sky/paper from the source's own colours, keep only the
model's fine paper texture and the foreground (leaf tips, title label) from the outpainted image.
usage: python clean_margin.py <src.png> <outpainted.png> <scale> <out.png>
"""
import sys
from PIL import Image, ImageFilter, ImageChops, ImageDraw

src, opp, scale, outp = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4]
W, H = 1280, 672
im = Image.open(src).convert("RGB")
op = Image.open(opp).convert("RGB")
cw, ch = int(W * scale), int(H * scale)
small = im.resize((cw, ch), Image.LANCZOS)

# per-row colour taken from the shrunk picture's own right edge (skip leaves/branch), so the margin
# continues the picture's gradient; rows hidden by leaves are interpolated; below the picture -> paper
smp = small.load()
def edge(y):
    px = [smp[x, y] for x in range(cw - 90, cw - 30, 3)]
    ok = [c for c in px if not ((c[1] >= c[2] - 10 and sum(c) < 450) or (c[0] > c[2] + 60 and sum(c) < 500))]
    if len(ok) < len(px) * 0.6:
        return None
    return [sum(c[i] for c in ok) / len(ok) for i in range(3)]
paper = [sum(sp[x, y][i] for x in range(560, 900, 6) for y in range(600, 668, 4)) / (len(range(560, 900, 6)) * len(range(600, 668, 4))) for i in range(3)] if (sp := im.load()) else None
raw = [edge(y) if y < ch - 4 else None for y in range(H)]
known = [y for y, c in enumerate(raw) if c is not None]
for y in range(H):
    if raw[y] is None:
        prev = max([k for k in known if k < y], default=None)
        nxt = min([k for k in known if k > y], default=None)
        if prev is None:
            raw[y] = raw[nxt]
        elif nxt is None:
            t = min(1.0, (y - prev) / 120)
            raw[y] = [raw[prev][i] * (1 - t) + paper[i] * t for i in range(3)]
        else:
            t = (y - prev) / (nxt - prev)
            raw[y] = [raw[prev][i] * (1 - t) + raw[nxt][i] * t for i in range(3)]
K = 6
rows = []
for y in range(H):
    w = raw[max(0, y - K): y + K + 1]
    rows.append(tuple(int(sum(r[i] for r in w) / len(w)) for i in range(3)))
base = Image.new("RGB", (W, H))
for y, c in enumerate(rows):
    base.paste(c, (0, y, W, y + 1))

# fine paper texture taken from the source's own plain paper (high-pass), tiled with mirroring
patch = im.crop((560, 560, 900, 668))
pb = patch.filter(ImageFilter.GaussianBlur(5))
tp, tn = ImageChops.subtract(patch, pb), ImageChops.subtract(pb, patch)
def tile(t):
    out = Image.new("RGB", (W, H)); pw, ph = t.size
    for ty in range(0, H, ph):
        for tx in range(0, W, pw):
            u = t
            if (tx // pw) % 2: u = u.transpose(Image.FLIP_LEFT_RIGHT)
            if (ty // ph) % 2: u = u.transpose(Image.FLIP_TOP_BOTTOM)
            out.paste(u, (tx, ty))
    return out
# sky grain from the picture's own clean sky (top, between the bird and the right edge)
sky = small.crop((cw - 300, 0, cw - 40, 60))
sb = sky.filter(ImageFilter.GaussianBlur(5))
sp_, sn_ = ImageChops.subtract(sky, sb), ImageChops.subtract(sb, sky)
wsky = Image.new("L", (W, H))
for y, c in enumerate(rows):
    wsky.paste(max(0, min(255, int((c[2] - c[0] - 10) * 255 / 60))), (0, y, W, y + 1))
pos = Image.composite(tile(sp_), tile(tp), wsky)
neg = Image.composite(tile(sn_), tile(tn), wsky)
bg = ImageChops.subtract(ImageChops.add(base, pos), neg)
blur = op.filter(ImageFilter.GaussianBlur(1))

# foreground alpha in the outpainted image: far from the row colour -> foreground
opx, a = op.load(), Image.new("L", (W, H), 0)
ap = a.load()
bl = blur.load()
for y in range(H):
    r0, g0, b0 = rows[y]
    for x in range(W):
        r, g, b = bl[x, y]
        d = abs(r - r0) + abs(g - g0) + abs(b - b0)
        lum = (r + g + b) / 3
        if lum > 150 and max(r, g, b) - min(r, g, b) < 90:   # light, unsaturated: paper/sky, never foreground
            continue
        ap[x, y] = max(0, min(255, int((d - 60) * 255 / 60)))
a = a.filter(ImageFilter.GaussianBlur(0.8))
# title label: keep the outpainted label exactly (find its pale yellow box in the lower left)
xs, ys = [], []
for y in range(H // 2, H, 2):
    for x in range(0, W // 2, 2):
        r, g, b = opx[x, y]
        if r > 215 and g > 195 and 60 < b < 175 and r - b > 60:
            xs.append(x); ys.append(y)
if xs:
    ImageDraw.Draw(a).rectangle((min(xs) - 2, min(ys) - 2, max(xs) + 2, max(ys) + 2), fill=255)
margin = Image.composite(op, bg, a)

# content area: the untouched source picture; soft hand-over to the rebuilt margin
canvas = Image.new("RGB", (W, H)); canvas.paste(margin); canvas.paste(small, (0, 0))
band = 56
m = Image.new("L", (W, H), 255)
ImageDraw.Draw(m).rectangle((0, 0, cw - band, ch - band), fill=0)
# old (cut) title label in the source: hand that patch to the rebuilt margin too
m = m.filter(ImageFilter.GaussianBlur(14))
m3 = Image.new("L", (W, H), 0)
ImageDraw.Draw(m3).rectangle((-80, int(500 * scale) - 40, int(310 * scale) + 30, H + 80), fill=255)
m = ImageChops.lighter(m, m3.filter(ImageFilter.GaussianBlur(16)))
Image.composite(margin, canvas, m).save(outp)
print("saved", outp)
