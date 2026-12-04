"""Shrink a finished cover into the upper-left and let MOSS-Image paint the new margin (outpaint).
usage: python outpaint.py <src.png> <layout.json> <outdir> <scale> <seed>...
"""
import json, sys, time, shutil
from pathlib import Path
import requests
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cover_moss as cm

src, layp, outdir, scale = sys.argv[1], sys.argv[2], Path(sys.argv[3]), float(sys.argv[4])
seeds = [int(s) for s in sys.argv[5:]]
lay = json.loads(Path(layp).read_text(encoding="utf-8"))
W, H = 1280, 672
im = Image.open(src).convert("RGB")
cw, ch = int(W * scale), int(H * scale)
small = im.resize((cw, ch), Image.LANCZOS)
# background fill: per-row paper/sky colour from the shrunk picture (skip leaves, bird, berries)
def bg(row):
    px = [small.getpixel((x, row)) for x in range(0, cw, 4)]
    ok = [c for c in px if not (c[1] > c[0] + 8 and sum(c) < 360) and not (c[0] > 180 and c[2] < 120) and sum(c) > 60]
    ok = ok or px
    ok.sort(key=sum)
    return ok[len(ok) // 2]
raw = [bg(min(int(y * scale), ch - 1)) for y in range(H)]
K = 24
rows = []
for y in range(H):
    win = raw[max(0, y - K): y + K + 1]
    rows.append(tuple(sorted(c[i] for c in win)[len(win) // 2] for i in range(3)))
canvas = Image.new("RGB", (W, H))
for y, c in enumerate(rows):
    canvas.paste(c, (0, y, W, y + 1))
canvas.paste(small, (0, 0))
# mask: white = repaint. new margin + a band inside the old right/bottom edges + the old title label
band = int(lay.get("band", 48))
m = Image.new("L", (W, H), 255)
d = ImageDraw.Draw(m)
d.rectangle((0, 0, cw - band, ch - band), fill=0)
lb = lay["old_label"]  # label box in the source image
m = m.filter(ImageFilter.GaussianBlur(12))
# old label: wide soft-edged patch so no tone step shows
lp = int(lay.get("label_pad", 36))
lr = [int(v * scale) - lp if i < 2 else int(v * scale) + lp for i, v in enumerate(lb)]
m2 = Image.new("L", (W, H), 0)
ImageDraw.Draw(m2).rectangle([min(lr[0], -60), lr[1], lr[2], H + 60], fill=255)
m2 = m2.filter(ImageFilter.GaussianBlur(lp * 0.8))
from PIL import ImageChops
m = ImageChops.lighter(m, m2)
# plain margin (far from the picture and the title) only gets a light repaint, so the sky gradient follows the fill
ms = float(lay.get("margin_strength", 1.0))
mc = m.copy()  # final composite uses the full mask
if ms < 1.0:
    keep = Image.new("L", (W, H), int(255 * ms))
    kd = ImageDraw.Draw(keep)
    kd.rectangle((0, 0, cw + 40, ch + 40), fill=255)          # edge band: full repaint for leaf tips
    for b in lay["boxes"]:
        if b.get("type") == "text":
            kd.rectangle((b["x"] - 40, b["y"] - 40, b["x"] + b["w"] + 40, b["y"] + b["h"] + 40), fill=255)
    keep = keep.filter(ImageFilter.GaussianBlur(30))
    m = ImageChops.multiply(m, keep)
for y in range(max(0, lr[1] + lp), min(H, lr[3])):
    canvas.paste(rows[y], (0, y, lr[2] - lp, y + 1))
tmp = outdir / "_op"
tmp.mkdir(parents=True, exist_ok=True)
canvas.save(tmp / "canvas.png"); m.convert("RGB").save(tmp / "mask.png")


def up(p):
    r = requests.post(cm.URL + "/upload/image", files={"image": (p.name, open(p, "rb"), "image/png")},
                      data={"overwrite": "true", "subfolder": "series_op"})
    j = r.json()
    return (j["subfolder"] + "/" if j.get("subfolder") else "") + j["name"]


cimg, mimg = up(tmp / "canvas.png"), up(tmp / "mask.png")
ids = []
for s in seeds:
    g = cm.graph(lay, s)
    g["20"] = {"class_type": "LoadImage", "inputs": {"image": cimg}}
    g["21"] = {"class_type": "LoadImageMask", "inputs": {"image": mimg, "channel": "red"}}
    g["22"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["20", 0], "vae": ["3", 0]}}
    g["23"] = {"class_type": "SetLatentNoiseMask", "inputs": {"samples": ["22", 0], "mask": ["21", 0]}}
    g["24"] = {"class_type": "DifferentialDiffusion", "inputs": {"model": ["6", 0]}}
    g["13"]["inputs"]["model"] = ["24", 0]
    g["14"]["inputs"]["model"] = ["24", 0]
    g["14"]["inputs"]["latent_image"] = ["23", 0]
    del g["11"]
    ids.append((s, cm.post("/prompt", {"prompt": g})["prompt_id"]))
for s, pid in ids:
    while True:
        h = cm.post(f"/history/{pid}").get(pid)
        if h and h.get("status", {}).get("completed") is not None:
            break
        time.sleep(5)
    if h["status"].get("status_str") != "success":
        print("failed", s, json.dumps(h["status"].get("messages", []))[-800:]); continue
    for node in h["outputs"].values():
        for i in node.get("images", []):
            gen = Image.open(cm.OUT / i.get("subfolder", "") / i["filename"]).convert("RGB")
            # keep the original pixels where the mask is black
            # colour-match the margin to the source sky: per-row target from a clean column of the source
            sx0, sx1, sky_end = lay.get("sky_cols", [1150, 1270]) + [lay.get("sky_end", 220)]
            paper = [sum(im.getpixel((x, y))[i] for x in range(600, 900, 10) for y in range(600, 670, 10)) / 210 for i in range(3)]
            def tgt(ya):
                if ya < sky_end:
                    return [sum(im.getpixel((x, int(ya)))[i] for x in range(sx0, sx1, 6)) / len(range(sx0, sx1, 6)) for i in range(3)]
                t = min(1, (ya - sky_end) / 120)
                a = tgt(sky_end - 1)
                return [a[i] * (1 - t) + paper[i] * t for i in range(3)]
            gp = gen.load()
            xs = range(cw + 30, W, 8)
            cur = [[sum(gp[x, y][i] for x in xs) / len(xs) for i in range(3)] for y in range(H)]
            off = []
            for y in range(H):
                w = cur[max(0, y - 6): y + 7]
                c = [sum(r[i] for r in w) / len(w) for i in range(3)]
                t = tgt(y / scale)
                off.append([t[i] - c[i] for i in range(3)])
            adj = gen.copy(); ap = adj.load()
            for y in range(H):
                o = off[y]
                for x in range(W):
                    if x >= cw - 60 or y >= ch - 60:
                        r, g, b = gp[x, y]
                        ap[x, y] = (max(0, min(255, int(r + o[0]))), max(0, min(255, int(g + o[1]))), max(0, min(255, int(b + o[2]))))
            # don't recolour the title label
            for b in lay["boxes"]:
                if b.get("type") == "text":
                    bx = (b["x"] - 20, b["y"] - 20, b["x"] + b["w"] + 20, b["y"] + b["h"] + 20)
                    adj.paste(gen.crop(bx), bx[:2])
            out = Image.composite(adj, canvas, mc)
            p = outdir / f"{lay['name']}-x{int(scale*100)}-s{s}.png"
            out.save(p); print("saved", p)
