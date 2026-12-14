"""Series cover images with MOSS-Image in ComfyUI (http://127.0.0.1:8188). The layout is a JSON file:

  {"name": "a-exonmap", "width": 1280, "height": 672, "seeds": [1, 2], "batch": 1,
   "caption": "whole-image description (NegPip weights like (photo:-2) work)",
   "negative": "...",
   "boxes": [{"x": 0, "y": 0, "w": 100, "h": 100, "type": "obj"|"text", "text": "exact text for text boxes",
              "desc": "what is in this box", "palette": ["#RRGGBB"]}, ...]}   # background first, foreground last

Boxes go through Create Bounding Boxes (PPM) -> MOSS-Image Layout Prompt, so text boxes render their exact text.
Optional "refs": ["<image path>", ...] (+ "ref_strength", default 1.0): reference images (style / composition) shown to the
text encoder through MOSS-Image Edit (PPM), without a VAE and without an edit LoRA (2026-12-04). Scaled to ~1 MP first.
Optional "init": "<image>", "mask": "<image, white = redraw>", "denoise": 0.5 redraws part of an existing picture
(img2img; paste the untouched part back afterwards so the VAE round trip does not soften it).
Needs the GPU (stop Strata first). Output: <out_dir>/<name>-s<seed>_0000N_.png

usage: python cover_moss.py <layout.json> [<layout.json> ...] --out <dir>
"""
import argparse
import json
import shutil
import time
import urllib.request
from pathlib import Path

URL = "http://127.0.0.1:8188"
OUT = Path("E:/comfyui-data/output")


def upload(path: str) -> str:
    import requests
    p = Path(path)
    with p.open("rb") as f:
        r = requests.post(URL + "/upload/image", files={"image": (p.name, f)},
                          data={"subfolder": "series_refs", "overwrite": "true"}, timeout=60)
    j = r.json()
    return (j["subfolder"] + "/" if j.get("subfolder") else "") + j["name"]


def graph(lay: dict, seed: int, refs: list[str] | None = None) -> dict:
    W, H = lay.get("width", 1280), lay.get("height", 672)
    boxes = [{"x": b["x"], "y": b["y"], "width": b["w"], "height": b["h"],
              "metadata": {"type": b.get("type", "obj"), "text": b.get("text", ""), "desc": b.get("desc", ""),
                           "palette": b.get("palette", []), "frame": [W, H]}} for b in lay["boxes"]]
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": lay.get("unet", "MOSS/moss_image_sft_int8_convrot.safetensors"),
                                                     "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3.5_9b_w4a8_gptq.safetensors", "type": "moss_image", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "flux2-vae_small.safetensors"}},
        "4": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 5}},
        "5": {"class_type": "SkipLayerGuidanceDiTSimple", "inputs": {"model": ["4", 0], "double_layers": "", "single_layers": "22",
                                                                     "start_percent": 0, "end_percent": 1}},
        "6": {"class_type": "CLIPNegPip", "inputs": {"model": ["5", 0], "clip": ["2", 0]}},
        "7": {"class_type": "CreateBoundingBoxesPPM", "inputs": {"width": W, "height": H, "editor_state": {"__value__": boxes},
                                                                 "last_incoming": {"__value__": []}}},
        "8": {"class_type": "MOSSImageLayoutPrompt", "inputs": {"prompt": lay["caption"], "element": ["7", 2], "width": W, "height": H,
                                                                "character_boxes": ""}},
        "9": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["6", 1], "text": ["8", 0]}},
        "10": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["6", 1], "text": lay.get("negative", "")}},
        "11": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": W, "height": H, "batch_size": lay.get("batch", 1)}},
        "12": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "13": {"class_type": "BasicScheduler", "inputs": {"model": ["6", 0], "scheduler": "sgm_uniform", "steps": lay.get("steps", 50), "denoise": 1}},
        "14": {"class_type": "SamplerCustom", "inputs": {"model": ["6", 0], "add_noise": True, "noise_seed": seed, "cfg": lay.get("cfg", 5),
                                                         "positive": ["9", 0], "negative": ["10", 0], "sampler": ["12", 0],
                                                         "sigmas": ["13", 0], "latent_image": ["11", 0]}},
        "15": {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["3", 0]}},
        "16": {"class_type": "SaveImage", "inputs": {"images": ["15", 0], "filename_prefix": f"series/{lay['name']}-s{seed}"}},
    }
    if refs:   # reference images -> patched CLIP (the text encoder sees them)
        edit = {"clip": ["2", 0], "edit_format": lay.get("ref_format", "ai-toolkit"),
                "image_strength": lay.get("ref_strength", 1.0)}
        for i, name in enumerate(refs, 1):
            g[f"3{i}"] = {"class_type": "LoadImage", "inputs": {"image": name}}
            g[f"4{i}"] = {"class_type": "ImageScaleToTotalPixels",
                          "inputs": {"image": [f"3{i}", 0], "upscale_method": "lanczos", "megapixels": 1.0, "resolution_steps": 1}}
            edit[f"images.image_{i - 1}"] = [f"4{i}", 0]   # autogrow names start at image_0
        g["30"] = {"class_type": "MOSSImageEditPPM", "inputs": edit}
        g["6"]["inputs"]["clip"] = ["30", 0]
    if lay.get("init"):   # redraw part of an existing picture: "init" image, "mask" (white = redraw), "denoise"
        g["50"] = {"class_type": "LoadImage", "inputs": {"image": lay["_init"]}}
        g["51"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["50", 0], "vae": ["3", 0]}}
        lat = ["51", 0]
        if lay.get("mask"):
            g["52"] = {"class_type": "LoadImageMask", "inputs": {"image": lay["_mask"], "channel": "red"}}
            g["53"] = {"class_type": "SetLatentNoiseMask", "inputs": {"samples": lat, "mask": ["52", 0]}}
            lat = ["53", 0]
        g["14"]["inputs"]["latent_image"] = lat
        g["13"]["inputs"]["denoise"] = lay.get("denoise", 0.5)
    return g


def post(path: str, data: dict | None = None) -> dict:
    req = urllib.request.Request(URL + path, json.dumps(data).encode() if data is not None else None,
                                 {"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("layouts", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    ids = []
    for f in a.layouts:
        lay = json.loads(Path(f).read_text(encoding="utf-8"))
        refs = [upload(r) for r in lay.get("refs") or []]
        for k in ("init", "mask"):
            if lay.get(k):
                lay["_" + k] = upload(lay[k])
        for s in lay.get("seeds", [1]):
            ids.append(post("/prompt", {"prompt": graph(lay, s, refs)})["prompt_id"])
    print("queued", len(ids), flush=True)
    for pid in ids:
        while True:
            h = post(f"/history/{pid}").get(pid)
            if h and h.get("status", {}).get("completed") is not None:
                break
            time.sleep(5)
        for node in h.get("outputs", {}).values():
            for im in node.get("images", []):
                src = OUT / im.get("subfolder", "") / im["filename"]
                shutil.copy(src, out / im["filename"])
                print("saved", out / im["filename"], flush=True)
        if h["status"].get("status_str") != "success":
            print("failed", pid, json.dumps(h["status"].get("messages", []))[-500:], flush=True)


if __name__ == "__main__":
    main()
