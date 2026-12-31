"""Render a validated, local shot specification to numbered PNGs."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from functools import lru_cache

ROOT = Path(__file__).resolve().parent
WHITE = (246, 245, 238)
BASE = (14, 17, 24)


def mix(a, b, t):
    return tuple(round(x * (1 - t) + y * t) for x, y in zip(a, b))


def ease(t):
    return 1 - (1 - min(1, max(0, t))) ** 4


@lru_cache(maxsize=128)
def font(size, locale=""):
    from PIL import ImageFont
    candidates = [os.environ.get("REELWEAVE_FONT")]
    if locale:
        candidates.append("NotoSans" + locale + "-Bold.ttf")
    candidates.extend(("Inter_700Bold.ttf", "Arial Bold.ttf", "arialbd.ttf",
                       "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"))
    for name in filter(None, candidates):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def layout(text, width, height, limit):
    """Wrap then scale the actual glyph bounds, including long unbroken tokens."""
    lang = "Kannada" if re.search("[ಀ-೿]", text) else "Devanagari" if re.search("[ऀ-ॿ]", text) else ""
    size = max(6, round(limit))
    while size >= 6:
        face = font(size, lang)
        lines, line = [], ""
        for word in text.split():
            candidate = (line + " " + word).strip()
            if face.getlength(candidate) <= width:
                line = candidate
                continue
            if line:
                lines.append(line)
            line = ""
            for letter in word:
                if line and face.getlength(line + letter) > width:
                    lines.append(line)
                    line = ""
                line += letter
        if line:
            lines.append(line)
        if not lines:
            return [], face, 0
        heights = [face.getbbox(s)[3] - face.getbbox(s)[1] for s in lines]
        stride = max(round(size * 1.04), max(heights) + size * .1)
        if stride * len(lines) <= height and all(face.getbbox(s)[2] <= width for s in lines):
            return lines, face, stride
        size -= max(1, size // 16)
    raise ValueError("Text does not fit. Split this shot into shorter lines.")


def frames(scene, dest):
    from PIL import Image, ImageDraw, ImageOps

    chart = scene["kind"] == "chart"
    count = scene["frames"]
    w0, h0 = scene["width"], scene["height"]
    scale = 2 if min(w0, h0) < 800 else 1
    w, h = w0 * scale, h0 * scale
    u = min(w, h)
    pad = int(.075 * u)
    stripe = max(1, round(.002 * u))
    accent = tuple(bytes.fromhex(scene["accent"][1:]))
    # Brighten near-black ink only where it carries information.
    if sum(accent) < 165:
        accent = mix(accent, WHITE, .60)
    plain = Image.new("RGB", (w, h), BASE)
    glow = ImageOps.colorize(Image.radial_gradient("L"), mix(BASE, accent, .23), BASE, whitepoint=125)
    glow = glow.resize((2*u, 2*u))
    plain.paste(glow, (w - round(1.11*u), -round(.91*u)))
    brand = scene["brand"]
    mark = font(round(u * .038))
    available = w - 2 * pad
    title = scene["text"]
    if chart:
        vals = scene["values"]
        if not (1 <= len(vals) <= 12 and all(type(x) in (int, float) and math.isfinite(x) for x in vals)):
            raise ValueError("Charts require 1 to 12 finite values.")
        lines, face, stride = layout(title, available, .205*h, .089*u)
        lo, hi = min(0, min(vals)), max(0, max(vals))
        # Normalize before subtracting to keep a finite span with large signed inputs.
        magnitude = max(-lo, hi) or 1
        left = pad + .095*u
        right = w - pad - .24*u
        def axis(n):
            return left + (right-left) * (n/magnitude - lo/magnitude) / (
                hi/magnitude - lo/magnitude or 1)
        first = .42*h if lines else .25*h
        pitch = min(.15*u, (.88*h - first)/len(vals))
        first += (.88*h - first - len(vals)*pitch) * .3
        labels = [str(x) if type(x) is int else format(x, ".7g") for x in vals]
        digits = font(max(10, round(min(.044*u, .53*pitch))))
        if any(digits.getlength(s) > .215*u for s in labels):
            raise ValueError("Use shorter chart labels or rescale values into larger units.")
    else:
        lines, face, stride = layout(title, available, .52*h, .163*u)

    def point(theta, radius, center):
        return (round(center[0] + radius * math.cos(theta)),
                round(center[1] + radius * math.sin(theta)))

    for frame in range(count):
        t = frame / max(1, count - 1)
        img = plain.copy()
        d = ImageDraw.Draw(img)
        if not chart:
            center = (w - .15*u, .16*h)
            for i in range(8):
                radius = (.145 + .047*i + t*.025)*u
                start = -.4 + (.31*t + .046*i)*math.tau
                end = start + 1.03 + .075*i
                faint = mix(BASE, accent, .44 - .041*i)
                d.arc((*point(math.pi*1.25, radius*math.sqrt(2), center),
                       *point(math.pi*.25, radius*math.sqrt(2), center)),
                      0, 360, fill=faint, width=stripe)
                d.line([point(start + j*(end-start)/54, radius, center) for j in range(55)],
                       fill=mix(faint, accent, .84 - .085*i), width=stripe*2)
                if i == 2:
                    d.circle(point(end, radius, center), .017*u, fill=WHITE)
            # Calm the center of the composition behind the copy.
            mask = Image.linear_gradient("L").resize((1, h)).point(
                lambda v: max(0, min(245, (v - 47) * 4)))
            img.paste(BASE, (0, 0, w, h), mask.resize((w, h)))
        y = pad + .024*u
        for i in range(3):
            x = pad + i*.018*u
            d.line((x, y+.017*u, x+.011*u, y-.017*u), fill=accent, width=round(.009*u))
        d.text((pad+.066*u, y), brand, fill=WHITE, font=mark, anchor="lm")
        top = (.185*h if chart else .55*h - len(lines)*stride*.5)
        for i, line in enumerate(lines):
            alpha = ease(.16 + t*3.3 - i/max(1,len(lines))*.8)
            color = accent if not chart and i == len(lines)-1 and i > 0 else WHITE
            box = face.getbbox(line)
            d.text((pad-box[0], top + i*stride - box[1] + (1-alpha)*.34*stride),
                   line, fill=mix(BASE, color, alpha), font=face)
        if chart:
            zero = axis(0)
            d.line((zero, first, zero, first+len(vals)*pitch), fill="#737A88", width=stripe)
            for i, v in enumerate(vals):
                y = first + (i+.5)*pitch
                a = ease(.07 + t*1.95 - .5*i/len(vals))
                x = zero + (axis(v)-zero)*a
                radius = pitch*.16
                d.rectangle((left, y-radius, right, y+radius), fill="#262B35")
                if x != zero:
                    d.rectangle((min(x,zero), y-radius, max(x,zero), y+radius),
                                fill=accent if v >= 0 else WHITE)
                d.text((pad, y), f"{i+1:02}", font=digits, anchor="lm", fill="#AEB6C7")
                d.text((w-pad, y), labels[i], font=digits, anchor="rm", fill=WHITE)
        y = h-pad
        d.line((pad, y, w-pad, y), fill="#43464D", width=2*stripe)
        d.line((pad, y, pad+available*t, y), fill=accent, width=2*stripe)
        if scale > 1:
            img = img.resize((w0,h0), Image.Resampling.LANCZOS)
        img.save(dest / f"f{frame+1:04d}.png", compress_level=2)


def render(path):
    scene = json.loads(path.read_text(encoding="utf-8"))
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", scene["accent"]):
        raise ValueError("Invalid accent color.")
    for key, maximum in (("frames", 3600), ("height", 1920), ("width", 1920), ("fps", 30)):
        if type(scene[key]) is not int or not 1 <= scene[key] <= maximum:
            raise ValueError(f"Invalid {key}")
    if scene["kind"] in ("type", "chart"):
        frames(scene, path.parent)
    elif scene["kind"] == "three":
        subprocess.run(["node", str(ROOT / "motion.cjs"), str(path)], check=True, cwd=ROOT)
    elif scene["kind"] == "manim":
        subprocess.run([sys.executable, str(ROOT / "manim_scene.py"), str(path)], check=True, cwd=ROOT)
    else:
        raise ValueError("Unsupported graphics kind.")


if __name__ == "__main__":
    render(Path(sys.argv[1]).resolve())
