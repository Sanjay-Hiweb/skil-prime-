"""Opt-in local media adapters. Neither model names nor workflows come from prompts."""

import argparse
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode
import wave


RATE = 48000


def configured_file(key, extension):
    path = Path(os.environ.get(key, "")).expanduser()
    if not path.is_absolute() or path.suffix.lower() != extension or not path.is_file():
        raise ValueError(f"Set {key} to a trusted local {extension} file with an absolute path.")
    return path.resolve()


def executable(name):
    binary = shutil.which(name)
    if not binary:
        raise ValueError(f"Missing {name} on PATH. See docs/extras.md.")
    return binary


def read_json(path):
    if path.stat().st_size > 4_000_000:
        raise ValueError("JSON exceeds 4 MB.")
    return json.loads(path.read_text(encoding="utf-8"))


def request(path, data=None, image=False):
    """Talk directly to loopback. No system proxies or HTTP redirects."""
    conn = http.client.HTTPConnection("127.0.0.1", 8188, timeout=30)
    try:
        body = json.dumps(data).encode("utf-8") if data is not None else None
        conn.request("POST" if body else "GET", path, body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Local ComfyUI returned HTTP {response.status}. Check its console.")
        limit = 32_000_000 if image else 8_000_000
        raw = response.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("ComfyUI response exceeds the size limit.")
        return raw if image else json.loads(raw)
    finally:
        conn.close()


def workflow(text):
    graph = read_json(configured_file("REELWEAVE_COMFY_WORKFLOW", ".json"))
    if not isinstance(graph, dict) or not isinstance(text, str) or not text.strip():
        raise ValueError("Expected an API workflow and a nonempty prompt.")
    replaced = False
    for node in graph.values():
        if not isinstance(node, dict) or "class_type" not in node:
            raise ValueError("Export ComfyUI in API format.")
        # Never substitute paths, class names, URLs, negative prompts or JSON syntax.
        if (node["class_type"] == "CLIPTextEncode"
                and node["inputs"].get("text") == "{{prompt}}"):
            node["inputs"]["text"] = text
            replaced = True
    if not replaced:
        raise ValueError("Set positive CLIPTextEncode text to {{prompt}} in the API workflow.")
    return graph


def comfy(scene):
    graph = workflow(read_json(scene)["text"])
    ticket = request("/prompt", {"prompt": graph})
    job = ticket.get("prompt_id", "")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", job):
        raise RuntimeError("Local ComfyUI did not issue a valid prompt ID.")
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        record = request("/history/" + job).get(job)
        if record is None:
            time.sleep(1)
            continue
        if record.get("status", {}).get("status_str") == "error":
            raise RuntimeError("ComfyUI generation failed. Inspect the local queue history.")
        for outputs in record.get("outputs", {}).values():
            for item in outputs.get("images", []):
                if item.get("type") != "output":
                    continue
                query = urlencode({"filename": item["filename"],
                                   "subfolder": item.get("subfolder", ""), "type": "output"})
                data = request("/view?" + query, image=True)
                if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                    raise ValueError("Expected a PNG from a SaveImage node.")
                save = scene.with_name("generated.png")
                with tempfile.TemporaryDirectory(dir=scene.parent) as folder:
                    tmp = Path(folder) / "result.png"
                    tmp.write_bytes(data)
                    tmp.replace(save)
                return
        raise RuntimeError("ComfyUI workflow produced no saved images.")
    raise TimeoutError("Local generation exceeded ten minutes. Check ComfyUI before retrying.")


def speak(model, text, wav):
    subprocess.run([executable("piper"), "-m", str(model), "-f", str(wav)],
                   input=(text + "\n").encode("utf-8"), check=True, timeout=180,
                   stdout=subprocess.DEVNULL)


def fit(wav, samples):
    """Preserve pitch and pad short utterances. Never silently omit a phrase."""
    with wave.open(str(wav), "rb") as audio:
        seconds = audio.getnframes() / audio.getframerate()
    if seconds <= 0:
        raise ValueError("Piper returned empty audio.")
    speed = max(1.0, seconds * RATE / (samples * 0.95))
    if speed > 2.0:
        raise ValueError("Narration needs over 2x speed. Shorten the text or lengthen this shot.")
    filters = f"aresample={RATE},atempo={speed:.8f},apad=whole_len={samples}"
    result = subprocess.run([executable("ffmpeg"), "-nostdin", "-v", "error",
                             "-i", str(wav), "-af", filters, "-ac", "1",
                             "-f", "s16le", "pipe:1"], check=True,
                            timeout=60, stdout=subprocess.PIPE)
    if len(result.stdout) > samples * 2:
        raise ValueError("Narration exceeds the shot. Lengthen this shot.")
    return result.stdout.ljust(samples * 2, b"\x00")


def voice(timeline, model):
    config = model.with_suffix(".onnx.json")
    if (not model.is_file() or model.suffix != ".onnx" or model.is_symlink()
            or not config.is_file() or config.is_symlink()):
        raise ValueError("Expected a local .onnx voice and its .onnx.json file.")
    if read_json(config).get("phoneme_type") not in {"espeak", "text"}:
        raise ValueError("Use a self-contained Piper voice with espeak or text phonemes.")
    plan = read_json(timeline)
    fps, frames = plan["fps"], plan["frames"]
    if fps not in (24, 25, 30) or not isinstance(frames, int) or not 1 <= frames <= fps * 120:
        raise ValueError("Unsupported timeline duration or frame rate.")
    per_frame = RATE // fps
    with tempfile.TemporaryDirectory(dir=timeline.parent) as directory:
        path = Path(directory)
        dest = path / "voice.wav"
        with wave.open(str(dest), "wb") as out:
            out.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            cursor = 0
            for shot in plan["shots"]:
                n = shot["frames"]
                start = shot["start"]
                if (type(n) is not int or type(start) is not int or
                        start < cursor or n < 1 or start + n > frames):
                    raise ValueError("Overlapping or out-of-range shot in timeline.")
                out.writeframesraw(bytes((start - cursor) * per_frame * 2))
                text = " ".join(shot["text"].split())
                if text:
                    source = path / f"line-{start}.wav"
                    speak(model.absolute(), text, source)
                    out.writeframesraw(fit(source, n * per_frame))
                else:
                    out.writeframesraw(bytes(n * per_frame * 2))
                cursor = start + n
            out.writeframesraw(bytes((frames - cursor) * per_frame * 2))
        dest.replace(timeline.with_name("voice.wav"))


def transcribe(media, captions):
    model = configured_file("REELWEAVE_WHISPER_MODEL", ".pt")
    if not media.is_file() or captions.suffix.lower() != ".srt" or captions.exists():
        raise ValueError("Supply local media and a new .srt destination.")
    with tempfile.TemporaryDirectory(dir=captions.parent) as folder:
        subprocess.run([executable("whisper"), str(media.resolve()), "--model", str(model),
                        "--output_dir", folder, "--output_format", "srt", "--fp16", "False"],
                       check=True, timeout=3600)
        result = Path(folder) / (media.resolve().stem + ".srt")
        if not result.is_file() or not result.stat().st_size:
            raise ValueError("Whisper found no speech.")
        result.replace(captions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("comfy").add_argument("scene", type=Path)
    narration = commands.add_parser("voice")
    narration.add_argument("timeline", type=Path)
    narration.add_argument("model", type=Path)
    subtitles = commands.add_parser("transcribe")
    subtitles.add_argument("media", type=Path)
    subtitles.add_argument("captions", type=Path)
    args = parser.parse_args()
    if args.cmd == "comfy":
        comfy(args.scene)
    elif args.cmd == "voice":
        voice(args.timeline, args.model)
    else:
        transcribe(args.media, args.captions)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, wave.Error,
            http.client.HTTPException, subprocess.SubprocessError) as exc:
        sys.exit(f"ReelWeave extras: {exc}")
