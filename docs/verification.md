# Verification

## Development results

Verified December 31, 2026 on Debian 13, Linux x86-64, with Python 3.12.16,
Blood 0.0.28, Blender 4.3.2, FFmpeg 7.1.6 and Antigravity CLI 1.6.7.

| Check | Observed result |
| --- | --- |
| Blood type check and frozen build | Passed |
| Blood unit test (verdict cache bypassed) | 1 passed |
| Python test suite, including native integration tests | 22 passed, 0 skipped |
| Strict Antigravity plugin validation | Passed |
| MCP 2025-11-25 | Initialize, list tools, call tools |
| MCP 2026-07-28 | Server discovery, list tools, call tools |
| Local rendering through MCP | 24-frame H.264 MP4, 640 × 360, 24 fps |
| MCP cancellation | In-progress job reached cancelled status |
| Blender smoke test | Two distinct 360 × 640 frames and an editable .blend project |
| Graphics | Animated typography and signed-value charts in all three aspect ratios |
| Included demonstration | H.264, 360 × 640, 132 decoded frames, 24 fps, 5.5 seconds |

The Python suite includes tests for exact timeline duration, frame rounding,
asset confinement (including path traversal and symlink rejection), malformed
arguments, non-finite values, Unicode text preservation, oversized MCP calls,
unknown job IDs, shot reuse, user-provided audio, subtitles and cancellation.
Optional adapter tests exercise their contracts with mocked model/service responses
and synthetic PCM; they are separate from inference benchmarks.

The demonstration in [demo.mp4](demo.mp4) renders the reproducible
[demo.json](../examples/demo.json) shot list. It is silent and uses procedural
assets, with an animated product shot and typographic opening and closing scenes.

## Reproduce

Follow the [quick start](../README.md#quick-start) and make sure the pinned
Blood compiler, Blender, FFmpeg and FFprobe are on PATH. Then execute:

```sh
cd server
blood check
blood test
blood --frozen build
cd ..
python launch.py --setup
RW_TEST_BLENDER=1 python -m unittest discover -s tests -v
```

In Windows PowerShell, use `$env:RW_TEST_BLENDER = "1"` on a separate
line before running the Python suite. This enables the opt-in Blender smoke test.
The MCP tests require Blood. Tests involving native renderers are skipped if the
corresponding tool is absent. A skipped test is never evidence of native compatibility.

With Antigravity CLI installed, also run:

```sh
agy plugin validate . --strict
```

To verify the included demo independently:

```sh
ffprobe -v error -select_streams v:0 -count_frames -show_entries stream=codec_name,width,height,r_frame_rate,nb_read_frames,duration -of json docs/demo.mp4
```

## Automation and known limits

The proposed GitHub Actions workflow provisions Blood and the native renderers on
a Linux runner, then executes the integration suite. Its Windows and macOS jobs
cover Python planning and graphics only. These jobs have not yet been observed
running on GitHub. Native Blood MCP and Blender behavior on those systems remain
unverified.

Strict plugin validation checks the plugin manifest. It does not prove an
interactive Antigravity model session; protocol checks use the actual Blood
server over stdio.

No inference weights are bundled. Full Piper, Whisper and ComfyUI model
inference and hardware-dependent optional renderers require separately configured
environments. No paid service is required for the included demo. Uploaded product
photos must be supplied as local image assets; reproducing an exact 3D product from
a photo is outside the procedural renderer's scope.

Treat the MCP connection as trusted local software, with the same OS user
permissions as the assistant. Tool arguments are validated and passed directly
to subprocesses without a shell. Error responses distinguish failed tool calls
from successful structured results. Media assets must be in the configured assets
directory, and the optional ComfyUI adapter requires an explicitly trusted local
workflow. These constraints reduce risk but are not a sandbox for native media
decoders, model runtimes or third-party Blender and ComfyUI installations.
