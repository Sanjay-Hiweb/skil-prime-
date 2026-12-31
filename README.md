<div align="center">

# ReelWeave MCP

**From script to editable video. Locally.**

Blood · Blender · FFmpeg · Antigravity

[Quick start](#quick-start) · [Examples](examples) · [Architecture](docs/architecture.md) · [Contribute](CONTRIBUTING.md)

</div>

ReelWeave is an experimental open-source MCP server for directing code-generated videos through an AI assistant. It translates structured shot lists into a frame-accurate timeline, renders locally, and exports an MP4 alongside reusable scene data. The Blood server communicates with the assistant over MCP stdio. The assistant handles creative planning.

## See it in action

[![Watch the rendered demonstration](docs/demo.jpg)](docs/demo.mp4)

[Watch the video (MP4)](docs/demo.mp4) · [Reproduce the example](examples/demo.json)

Actual local output: 5.5 seconds, 360 × 640, 24 fps, 132 frames, H.264. Three shots combine animated typography with an editable Blender product turntable. The repository preview is compressed for download.

## Quick start

Install these prerequisites and make their commands available on PATH:

- Python 3.10 or newer
- [Blood 0.0.28](https://github.com/anomalyco/blood/releases/tag/v0.0.28), with its required native compiler and linker. Follow the release's platform instructions.
- [Blender](https://www.blender.org/download/) for 3D scenes (development tested with 4.3.2)
- [FFmpeg and FFprobe](https://ffmpeg.org/download.html) with H.264 encoding
- Git for fetching source dependencies

```sh
git clone --branch reelweave-mcp https://github.com/Sanjay-Hiweb/skil-prime-.git reelweave
cd reelweave
python -m pip install -r requirements.txt
python launch.py --setup
python reelweave.py doctor
```

The setup command builds the pinned Blood MCP binary and prints MCP configuration containing absolute paths. Copy its `reelweave` entry into your client's MCP configuration. In Antigravity, use the local MCP configuration or install this directory as a local plugin using its plugin tooling. Restart the client and check that the five video tools appear.

For a standalone local render:

```sh
python reelweave.py plan examples/demo.json
python reelweave.py render examples/demo.json
python reelweave.py wait JOB_ID
```

Replace JOB_ID with the render command's returned ID. Use the same Python environment for setup and rendering. On systems where the command is named `python3`, use that instead.

## Direct a video in Antigravity

> Make a vertical product video for ORBIT sparkling yuzu. Use a macro shot, a rotating can and a bold typographic end card. Export a draft with captions and editable scene files.

The AI assistant calls the MCP tools in this order:

| Tool | Purpose |
| --- | --- |
| `video_doctor` | Reports available dependencies and the local assets directory |
| `plan_video` | Validates a script or shot list and calculates exact timing |
| `render_video` | Starts a background render, returning a job ID |
| `video_status` | Reports progress and verified output |
| `cancel_video` | Requests cancellation of an unfinished render |

The built-in script parser uses simple shot templates and keyword matching. More creative direction comes from the assistant constructing explicit shots. Neither path requires a paid video-generation API.

## Capabilities

| Scene | What it does |
| --- | --- |
| hero / macro / orbit / bottle / space | Procedural Blender product and space animation |
| type / chart | Local animated text and numeric graphics |
| image / clip | Compose authorized local image or video files |
| manim / three / comfy | Optional local adapters, subject to dependency and workflow availability |

Three aspect ratios, three resolution tiers and 24/25/30 fps are supported. Shots have explicit frame durations. Optional captions and user-provided audio can be added. Optional Piper / Whisper workflows are described in [extras](docs/extras.md).

## Where files go

The default data directory is `~/ReelWeave` or the plugin's data directory. Override it with `REELWEAVE_HOME`. Put media in its `assets` directory. Job results contain the timeline and the rendered video. Blender shots retain editable scene files.

## Project status

Pre-release / v0.1.0. The project is under active development. It uses procedural scenes and local media, with optional integrations for user-configured AI models. It does not promise arbitrary photorealistic text-to-video generation or a perfect reproduction of a product from one photo. Review outputs before publishing.

Platform support remains experimental wherever the Blood toolchain has not been verified. See [verification](docs/verification.md) for test results.

## License

MIT for ReelWeave source. Blender, Blood, FFmpeg, optional tools, fonts, models, and user assets retain their own licenses. The demo uses procedural assets.
