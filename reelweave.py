"""Local script-to-video planner, renderer and MCP worker. No remote API required."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid

from timeline import STUDIO, GRAPHICS, asset, plan, subtitles

ROOT = Path(__file__).resolve().parent
HOME = Path(os.environ.get("REELWEAVE_HOME") or os.environ.get("PLUGIN_DATA")
            or Path.home() / "ReelWeave").expanduser().resolve()
ASSETS = HOME / "assets"
JOBS = HOME / "jobs"
CACHE = HOME / "cache"
TERMINAL = {"completed", "failed", "cancelled"}
PYTHON = sys.executable
WORKER = Path(__file__).resolve()


class Cancelled(Exception):
    pass


def ensure_home():
    for folder in (ASSETS, JOBS, CACHE):
        folder.mkdir(parents=True, exist_ok=True)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, data):
    """Atomically replace a status or manifest; readers never see partial JSON."""
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def fetch_binary(name):
    value = shutil.which(name)
    if not value:
        raise ValueError(f"Missing {name} on PATH. Run reelweave.py doctor.")
    return value


def doctor():
    ensure_home()
    tools = {name: shutil.which(name) for name in
             ("blood", "blender", "ffmpeg", "ffprobe", "piper", "node", "whisper")}
    tools["Pillow"] = bool(importlib.util.find_spec("PIL"))
    tools["manim"] = bool(importlib.util.find_spec("manim"))
    tools["three"] = (ROOT / "renderers/node_modules/three").is_dir()
    tools["comfy_workflow"] = bool(os.environ.get("REELWEAVE_COMFY_WORKFLOW"))
    return {"home": str(HOME), "assets": str(ASSETS), "tools": tools,
            "ready": bool(tools["ffmpeg"] and tools["ffprobe"] and tools["Pillow"]),
            "required": ["ffmpeg", "ffprobe", "Pillow"],
            "optional": ["blender", "piper", "manim", "three", "comfy_workflow", "whisper"]}


def job_dir(job):
    if not isinstance(job, str) or not re.fullmatch(r"[a-f0-9]{16}", job):
        raise ValueError("Provide a valid 16-character job ID.")
    p = JOBS / job
    if not p.is_dir() or p.is_symlink() or not (p / "status.json").is_file():
        raise ValueError(f"Unknown job {job}.")
    return p


def update(folder, **new):
    state = read(folder / "status.json")
    state.update(new, updated_at=time.time())
    write(folder / "status.json", state)
    return state


def status(job):
    folder = job_dir(job)
    state = read(folder / "status.json")
    if state["status"] not in TERMINAL:
        state["cancel_requested"] = (folder / "cancel").exists()
        # A killed worker may leave no final status. Use timestamps instead of PID
        # probing (PIDs can be reused and namespaces may differ between clients).
        stale_after = 120 if state["status"] == "queued" else 180
        if time.time() - state.get("updated_at", state["created_at"]) > stale_after:
            state.update(status="failed", error="Worker stopped reporting progress. Inspect worker.log and render.log.")
    return state


def cancel(job):
    folder = job_dir(job)
    state = status(job)
    if state["status"] not in TERMINAL:
        (folder / "cancel").touch()
        state["cancel_requested"] = True
    return state


def check_cancel(folder):
    if (folder / "cancel").exists():
        raise Cancelled("Cancelled by user.")


def child_flags():
    return ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS}
            if os.name == "nt" else {"start_new_session": True})


def stop_child(proc):
    if proc.poll() is not None:
        return
    if os.name == "nt":
        # Terminate its descendants too. Never take PIDs from user input.
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            proc.kill()
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        proc.wait()


def run(folder, args, *, cwd=None, timeout=3600, stdout=None):
    """Run only trusted executables with argv. Poll for cancellation and bound runtime."""
    check_cancel(folder)
    log = folder / "render.log"
    with log.open("ab") as stream:
        stream.write(("\nRUN " + " ".join(map(str, args[:4])) + "\n").encode("utf-8"))
        stream.flush()
        proc = subprocess.Popen([str(a) for a in args], stdin=subprocess.DEVNULL,
                                stdout=stdout if stdout is not None else stream, stderr=stream, cwd=cwd or ROOT,
                                **child_flags())
        start = time.monotonic()
        heartbeat = start
        try:
            while proc.poll() is None:
                check_cancel(folder)
                now = time.monotonic()
                if now - heartbeat >= 10:
                    update(folder)
                    heartbeat = now
                if now - start > timeout:
                    raise TimeoutError(f"{Path(str(args[0])).name} exceeded {timeout} seconds.")
                time.sleep(.15)
        except BaseException:
            stop_child(proc)
            raise
        if proc.returncode:
            raise RuntimeError(f"{Path(str(args[0])).name} exited {proc.returncode}. Inspect {log}.")


def verify(plan):
    needed = {"ffmpeg", "ffprobe"}
    kinds = {shot["kind"] for shot in plan["shots"]}
    if kinds & STUDIO:
        needed.add("blender")
    if "three" in kinds:
        needed.add("node")
        if not (ROOT / "renderers/node_modules/three").is_dir():
            raise ValueError("Install the optional Three.js renderer dependencies first.")
    if "manim" in kinds and not importlib.util.find_spec("manim"):
        raise ValueError("Install the optional Manim renderer first.")
    if kinds & {"type", "chart"} and not importlib.util.find_spec("PIL"):
        raise ValueError("Install requirements.txt for Pillow graphics.")
    if "comfy" in kinds and not os.environ.get("REELWEAVE_COMFY_WORKFLOW"):
        raise ValueError("Configure REELWEAVE_COMFY_WORKFLOW before using ComfyUI.")
    if "voice" in plan:
        needed.add("piper")
        model = asset(ASSETS, plan["voice"], "voice")
        cfg = model.with_suffix(".onnx.json")
        if not cfg.is_file() or cfg.is_symlink():
            raise ValueError(f"Missing Piper sidecar {cfg.name}.")
    for exe in sorted(needed):
        fetch_binary(exe)


def file_digest(file, h):
    with file.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)


def shot_key(scene):
    # Reuse only deterministic renders. Include renderer source, input bytes, and tool versions.
    h = hashlib.sha256(json.dumps(scene, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    for path in (WORKER, ROOT / "timeline.py", *sorted((ROOT / "renderers").glob("*.py")),
                 *sorted((ROOT / "renderers").glob("*.cjs")),
                 *sorted((ROOT / "renderers").glob("package-lock.json"))):
        file_digest(path, h)
    for name in ("ffmpeg", "blender" if scene["kind"] in STUDIO else None,
                 "node" if scene["kind"] == "three" else None):
        if name:
            exe = Path(fetch_binary(name))
            h.update(f"{exe}:{exe.stat().st_mtime_ns}:{exe.stat().st_size}".encode())
    if scene.get("asset"):
        file_digest(asset(ASSETS, scene["asset"], scene["kind"]), h)
    font = os.environ.get("REELWEAVE_FONT")
    if font and Path(font).is_file():
        file_digest(Path(font), h)
    return h.hexdigest()


def video_info(path, folder=None):
    cmd = [fetch_binary("ffprobe"), "-v", "error", "-protocol_whitelist", "file,pipe",
           "-count_frames", "-select_streams", "v:0", "-show_entries",
           "stream=width,height,r_frame_rate,nb_read_frames,codec_name",
           "-of", "json", str(path)]
    if folder is None:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=600)
        payload = json.loads(result.stdout)
    else:
        with tempfile.TemporaryFile(mode="w+b") as probe_output:
            run(folder, cmd, timeout=600, stdout=probe_output)
            probe_output.seek(0)
            payload = json.load(probe_output)
    stream = payload["streams"][0]
    rate, den = map(int, stream["r_frame_rate"].split("/"))
    return {"width": int(stream["width"]), "height": int(stream["height"]),
            "frames": int(stream["nb_read_frames"]), "fps": rate/den, "codec": stream["codec_name"]}


def validate_video(path, spec, folder=None):
    info = video_info(path, folder)
    for key in ("width", "height", "frames", "fps"):
        if info[key] != spec[key]:
            raise RuntimeError(f"Verification failed for {path.name}: {key} expected {spec[key]}, got {info[key]}.")
    if info["codec"] != "h264":
        raise RuntimeError("Expected H.264 output.")
    return info


def ffmpeg_args():
    return [fetch_binary("ffmpeg"), "-nostdin", "-hide_banner", "-v", "error",
            "-y", "-threads", "2"]


def encode_shot(folder, dest, scene):
    count, fps = scene["frames"], scene["fps"]
    kind = scene["kind"]
    image_input = None
    if kind in STUDIO:
        run(folder, [fetch_binary("blender"), "--background", "--factory-startup", "-t", "2",
                     "--python-exit-code", "1", "--python", ROOT / "renderers/studio.py",
                     "--", dest / "scene.json"])
    elif kind in GRAPHICS:
        run(folder, [PYTHON, ROOT / "renderers/graphics.py", dest / "scene.json"])
    elif kind == "comfy":
        run(folder, [PYTHON, ROOT / "renderers/extras.py", "comfy", dest / "scene.json"], timeout=750)
        image_input = dest / "generated.png"
    elif kind in {"image", "clip"}:
        source = asset(ASSETS, scene["asset"], kind)
        # Capture exact source content inside the editable job. Paths never become shell syntax.
        image_input = dest / ("source" + source.suffix.lower())
        shutil.copy2(source, image_input)
    size = f'{scene["width"]}:{scene["height"]}'
    command = ffmpeg_args()
    if image_input is None:
        if not all((dest / f"f{i:04d}.png").is_file() for i in range(1, count + 1)):
            raise RuntimeError(f"{kind} renderer did not produce all {count} frames.")
        command += ["-framerate", str(fps), "-start_number", "1", "-i", str(dest / "f%04d.png")]
    elif kind == "clip":
        demuxer = "matroska" if image_input.suffix == ".webm" else "mov"
        command += ["-stream_loop", "-1", "-protocol_whitelist", "file,pipe", "-f", demuxer, "-i", str(image_input)]
    else:
        demuxer = {".png": "png_pipe", ".jpg": "jpeg_pipe", ".jpeg": "jpeg_pipe",
                   ".webp": "webp_pipe"}[image_input.suffix.lower()]
        # Decode a single image via a fixed demuxer, and repeat its final frame.
        # This prevents an unexpected playlist or concat input from referring to other files.
        command += ["-protocol_whitelist", "file,pipe", "-framerate", str(fps),
                    "-f", demuxer, "-i", str(image_input)]
    filters = [f"scale={size}:force_original_aspect_ratio=decrease",
               f"pad={size}:(ow-iw)/2:(oh-ih)/2:color=black", "setsar=1", f"fps={fps}"]
    if image_input is not None and kind != "clip":
        filters.append(f"tpad=stop_mode=clone:stop={count}")
    if scene["effects"]:
        fade = min(3, count // 5)
        if fade:
            filters += [f"fade=t=in:s=0:n={fade}", f"fade=t=out:s={count-fade}:n={fade}"]
    command += ["-map", "0:v:0", "-an", "-filter_threads", "2", "-vf", ",".join(filters),
                "-frames:v", str(count), "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                "-threads", "2", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dest / "shot.mp4")]
    run(folder, command, cwd=dest)
    validate_video(dest / "shot.mp4", scene, folder)
    for frame in dest.glob("f*.png"):
        if re.fullmatch(r"f\d{4}\.png", frame.name):
            frame.unlink()


def render_shot(folder, dest, scene):
    key = shot_key(scene)
    entry = CACHE / key
    if scene["kind"] != "comfy" and entry.is_dir():
        try:
            validate_video(entry / "shot.mp4", scene, folder)
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError):
            pass
        else:
            shutil.copytree(entry, dest)
            return True
    dest.mkdir()
    write(dest / "scene.json", scene)
    encode_shot(folder, dest, scene)
    if scene["kind"] != "comfy" and not entry.exists() and shot_key(scene) == key:
        with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            staged = Path(tmp) / "entry"
            shutil.copytree(dest, staged)
            try:
                staged.rename(entry)
            except OSError:
                if not entry.exists():
                    raise
    return False


def build_video(folder, cfg):
    segments = []
    cached = 0
    for index, shot in enumerate(cfg["shots"], 1):
        check_cancel(folder)
        update(folder, current_shot=index)
        scene = {k: cfg[k] for k in ("width", "height", "brand", "accent", "quality", "fps", "effects")}
        scene.update({k: v for k, v in shot.items() if k != "start"})
        name = f"shot-{index:03d}"
        cached += render_shot(folder, folder / name, scene)
        segments.append(f"file '{name}/shot.mp4'")
        update(folder, completed_shots=index, cached_shots=cached,
               progress=round(90 * index / len(cfg["shots"]), 1))
    (folder / "clips.txt").write_text("\n".join(segments) + "\n", encoding="utf-8")
    (folder / "captions.srt").write_text(subtitles(cfg), encoding="utf-8")
    audio = None
    if "audio" in cfg:
        audio = asset(ASSETS, cfg["audio"], "audio")
    elif "voice" in cfg:
        run(folder, [PYTHON, ROOT / "renderers/extras.py", "voice", folder / "timeline.json",
                     asset(ASSETS, cfg["voice"], "voice")])
        audio = folder / "voice.wav"
    command = ffmpeg_args() + ["-f", "concat", "-safe", "1", "-i", "clips.txt"]
    if audio:
        demuxer = {".wav": "wav", ".mp3": "mp3", ".flac": "flac", ".m4a": "mov"}[audio.suffix.lower()]
        command += ["-protocol_whitelist", "file,pipe", "-f", demuxer, "-i", str(audio)]
    command += ["-map", "0:v:0"]
    if cfg["captions"]:
        # Burn captions by a fixed filename in a controlled working directory.
        command += ["-vf", "subtitles=captions.srt:force_style='Fontsize=14,Outline=2,MarginV=18'",
                    "-filter_threads", "2", "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                    "-threads", "2", "-pix_fmt", "yuv420p"]
    else:
        command += ["-c:v", "copy"]
    if audio:
        command += ["-map", "1:a:0", "-af", "apad", "-c:a", "aac", "-b:a", "192k"]
    else:
        command += ["-an"]
    command += ["-t", f'{cfg["frames"] / cfg["fps"]:.9f}', "-movflags", "+faststart", "export.tmp.mp4"]
    run(folder, command, cwd=folder)
    info = validate_video(folder / "export.tmp.mp4", cfg, folder)
    check_cancel(folder)
    output = folder / "video.mp4"
    (folder / "export.tmp.mp4").replace(output)
    update(folder, status="completed", progress=100, video=str(output),
           verified=info, captions=str(folder / "captions.srt"),
           project=str(folder), timeline=str(folder / "timeline.json"))


def worker(job):
    folder = job_dir(job)
    try:
        check_cancel(folder)
        update(folder, status="running", worker_pid=os.getpid())
        build_video(folder, read(folder / "timeline.json"))
    except Cancelled as exc:
        update(folder, status="cancelled", error=str(exc))
    except Exception as exc:
        update(folder, status="failed", error=str(exc), log=str(folder / "render.log"))


def start(request):
    ensure_home()
    cfg = plan(request, ASSETS)
    verify(cfg)
    job = uuid.uuid4().hex[:16]
    folder = JOBS / job
    folder.mkdir()
    write(folder / "request.json", request)
    write(folder / "timeline.json", cfg)
    write(folder / "status.json", {"job": job, "status": "queued", "progress": 0,
                                   "created_at": time.time(), "completed_shots": 0,
                                   "total_shots": len(cfg["shots"]), "cached_shots": 0})
    try:
        with (folder / "worker.log").open("ab") as log:
            subprocess.Popen([PYTHON, WORKER, "_worker", job],
                             cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                             close_fds=True, **child_flags())
    except OSError as exc:
        update(folder, status="failed", error=str(exc))
        raise
    return status(job)


def wait(job):
    while True:
        value = status(job)
        if value["status"] in TERMINAL:
            return value
        time.sleep(.5)


def rpc(name, args):
    ensure_home()
    if name == "video_doctor" and args == {}:
        return doctor()
    if name == "plan_video":
        return plan(args, ASSETS)
    if name == "render_video":
        return start(args)
    if name in {"video_status", "cancel_video"} and isinstance(args, dict) and set(args) == {"job"}:
        return (status if name == "video_status" else cancel)(args["job"])
    raise ValueError("Unknown tool or invalid arguments.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="cmd", required=True)
    subs.add_parser("doctor")
    for name in ("plan", "render"):
        subs.add_parser(name).add_argument("request", type=Path)
    for name in ("status", "wait", "cancel", "_worker"):
        subs.add_parser(name).add_argument("job")
    r = subs.add_parser("rpc")
    r.add_argument("name")
    r.add_argument("args")
    args = p.parse_args()
    ensure_home()
    if args.cmd == "_worker":
        worker(args.job)
        return 0
    if args.cmd == "doctor":
        result = doctor()
    elif args.cmd == "rpc":
        result = rpc(args.name, json.loads(args.args))
    elif args.cmd == "plan":
        result = plan(read(args.request), ASSETS)
    elif args.cmd == "render":
        result = start(read(args.request))
    else:
        result = {"status": status, "wait": wait, "cancel": cancel}[args.cmd](args.job)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(args.cmd == "wait" and result["status"] != "completed")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, TypeError, RuntimeError, OSError, KeyError, subprocess.SubprocessError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False))
        sys.exit(1)
