"""Normalize plain scripts and authored shot lists to a frame-accurate timeline."""
import math
import re
import textwrap
from pathlib import Path

STUDIO = {"hero", "macro", "orbit", "bottle", "space"}
GRAPHICS = {"type", "chart", "manim", "three"}
KINDS = STUDIO | GRAPHICS | {"image", "clip", "comfy"}
FIELDS = {"script", "shots", "brand", "accent", "format", "quality", "fps",
          "seconds", "effects", "captions", "audio", "voice"}
EXTENSIONS = {"clip": {".mp4", ".mov", ".webm"}, "image": {".jpg", ".png", ".jpeg", ".webp"},
              "audio": {".mp3", ".wav", ".flac", ".m4a"}, "voice": {".onnx"}}


def require(test, message):
    if not test:
        raise ValueError(message)


def number(n, low, high):
    return type(n) in (int, float) and low <= n <= high and math.isfinite(n)


def asset(folder, filename, kind):
    require(isinstance(filename, str) and re.fullmatch(r"[\w][\w. -]{0,119}", filename)
            and Path(filename).suffix.lower() in EXTENSIONS[kind], f"Invalid {kind} filename")
    path = folder / filename
    require(not path.is_symlink() and path.is_file() and path.resolve().parent == folder.resolve(),
            f"Place {filename} inside {folder} first.")
    return path


def split_script(script):
    require(isinstance(script, str) and 0 < len(script.strip()) <= 5000, "Provide a script of 1–5000 characters")
    rows = [line.strip() for line in script.splitlines() if line.strip()]
    if len(rows) == 1:
        rows = re.split(r"(?<=[.!?।])\s+", rows[0])
    result = []
    for line in rows:
        kind = "type"
        for pattern, template in [
            (r"\b(macro|close[- ]?up|droplets?)\b", "macro"),
            (r"\b(bottle|serum|skincare)\b", "bottle"),
            (r"\b(planet|galaxy|solar|moon|space)\b", "space"),
            (r"\b(orbit|rotate|turntable)\b", "orbit"),
            (r"\b(soda|can of|drink|yuzu|beverage|hero|sparkling)\b", "hero")]:
            if re.search(pattern, line, re.I):
                kind = template
                break
        for piece in textwrap.wrap(line, width=96):
            result.append({"kind": kind, "text": piece})
    return result


def plan(request, folder):
    require(isinstance(request, dict) and not set(request) - FIELDS, "Unknown top-level fields")
    require(("shots" in request) != ("script" in request), "Supply exactly one of script or shots")
    shots = request["shots"] if "shots" in request else split_script(request["script"])
    require(isinstance(shots, list) and 1 <= len(shots) <= 24, "Use 1–24 shots")
    cfg = {"quality":"draft", "fps":24, "brand":"ORBIT", "accent":"#ff750a",
           "format":"vertical", "captions":False, "effects":False}
    cfg.update({k:v for k,v in request.items() if k not in ("script", "shots", "seconds")})
    fps = cfg["fps"]
    require(type(fps) is int and fps in (24,25,30), "Choose 24, 25 or 30 fps")
    require(cfg["quality"] in ("draft","preview","full"), "Use draft, preview or full")
    require(cfg["format"] in ("vertical","wide","square"), "Use vertical, wide or square")
    require(isinstance(cfg["brand"], str) and 1 <= len(cfg["brand"].strip()) <= 12
            and cfg["brand"].isprintable(), "Use a 1–12 character brand")
    require(isinstance(cfg["accent"], str) and re.fullmatch(r"#[0-9a-fA-F]{6}", cfg["accent"]),
            "Use #RRGGBB for accent")
    for field in ("captions", "effects"):
        require(type(cfg[field]) is bool, f"{field} must be boolean")
    require(not ("audio" in cfg and "voice" in cfg), "Choose audio or voice")
    for field in ("voice", "audio"):
        if field in cfg:
            asset(folder, cfg[field], field)
    short = {"draft":360, "preview":540, "full":1080}[cfg["quality"]]
    long = short * 16 // 9
    cfg["width"], cfg["height"] = {"vertical":(short,long), "wide":(long,short),
                                   "square":(short,short)}[cfg["format"]]
    total = request.get("seconds")
    if "seconds" in request:
        require(number(total,1,120), "Use a 1–120 second total")
    start = 0
    result = []
    for i, shot in enumerate(shots):
        require(isinstance(shot,dict) and not set(shot) - {"kind","text","seconds","values","asset"},
                f"Invalid fields on shot {i+1}")
        kind, line = shot.get("kind"), shot.get("text")
        require(isinstance(kind,str) and kind in KINDS, f"Invalid template on shot {i+1}")
        require(isinstance(line,str) and 0 < len(line.strip()) <= 240
                and all(c.isprintable() or c == "\n" for c in line), "Shot text must be 1–240 printable characters")
        item = {"kind":kind, "text":line.strip(), "start":start}
        if kind in {"image","clip"}:
            asset(folder, shot.get("asset"),kind)
            item["asset"] = shot["asset"]
        else:
            require("asset" not in shot, "Only image and clip accept an asset")
        if kind == "chart":
            vals = shot.get("values")
            require(isinstance(vals,list) and 1 <= len(vals) <= 12 and
                    all(number(n,-1e9,1e9) for n in vals), "Supply 1–12 finite chart values")
            item["values"] = vals
        else:
            require("values" not in shot, "Only chart accepts values")
        if total is not None:
            require("seconds" not in shot, "Choose either overall or per-shot seconds")
            count = round(total*fps*(i+1)/len(shots)) - start
        else:
            duration = shot.get("seconds", max(2.5, len(line.split())/2.6))
            require(number(duration,0.5,120), "Invalid shot duration")
            count = round(duration*fps)
        require(count >= fps // 2, "Allow at least half a second per shot (frame rounded)")
        item["frames"] = count
        start += count
        result.append(item)
    require(fps <= start <= 120*fps, "Total video must be 1–120 seconds")
    return dict(cfg, shots=result, frames=start, seconds=start/fps)


def subtitles(timeline):
    def stamp(frame):
        ms = round(frame*1000/timeline["fps"])
        return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"
    cues = []
    for shot in timeline["shots"]:
        start = shot["start"]
        lines = textwrap.wrap(shot["text"], width=26 if timeline["format"]=="vertical" else 42)
        groups = ["\n".join(lines[i:i+2]) for i in range(0,len(lines),2)]
        for i, part in enumerate(groups):
            a = start + round(i*shot["frames"]/len(groups))
            b = start + round((i+1)*shot["frames"]/len(groups))
            cues.append(f"{len(cues)+1}\n{stamp(a)} --> {stamp(b)}\n{part}\n")
    return "\n".join(cues)
