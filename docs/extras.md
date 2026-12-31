# Optional local integrations

Install only the adapters you intend to use. Core Blender, text and chart renders work without model downloads. Models and assets must be obtained separately with appropriate rights.

## Three.js (animated WebGL geometry)

Install Node.js 22 or newer, then run these commands in the ReelWeave checkout:

```sh
cd renderers
npm ci
npx playwright install chromium
cd ..
```

On supported Linux distributions, Playwright may also need system browser dependencies. See the [Playwright browser installation guide](https://playwright.dev/docs/browsers). Alternatively, set `REELWEAVE_CHROMIUM` to the absolute path of a compatible installed Chromium executable. The renderer uses local Three.js modules, a temporary loopback server and a bundled geometry template. It does not load scripts from external websites. GPU hardware is optional if your Chromium installation supports software WebGL.

Select `three` as the shot kind to create animated geometry with overlay text. This template does not execute arbitrary JavaScript from prompts.

## Manim (mathematical motion graphics)

Install Manim and its platform dependencies following the [official installation guide](https://docs.manim.community/en/stable/installation.html). Use the same Python environment that runs ReelWeave. FFmpeg is also required. The included `manim` shot renders animated rings and Unicode text, and does not interpret arbitrary user-provided Python or LaTeX. More elaborate mathematical animation needs an additional reviewed template.

## ComfyUI (image generation)

Run a trusted local ComfyUI installation at `127.0.0.1:8188`. Export an API-format workflow, set its positive `CLIPTextEncode` text to the literal `{{prompt}}`, and set `REELWEAVE_COMFY_WORKFLOW` to the absolute JSON path. Include a `SaveImage` output node returning PNG. The `comfy` adapter requests an image according to the configured trusted workflow. It does not download a model or execute arbitrary workflows from prompts. ComfyUI custom nodes and the models you choose run independently and must be trusted.

## Piper (narration)

Install the `piper` CLI, then place an ONNX voice model and its matching `.onnx.json` configuration inside the local assets directory. Specify the model filename using the `voice` field. Ensure the voice license and usage permissions cover your intended use. If narration cannot fit the assigned shot without excessive speed-up, the render fails with an instruction to extend that shot.

## Whisper (local transcription)

Install the `whisper` CLI and set `REELWEAVE_WHISPER_MODEL` to the absolute path of a trusted local `.pt` checkpoint. Use `python renderers/extras.py transcribe MEDIA NEW_CAPTIONS.srt` for an explicit local transcription. This adapter does not download models automatically.

## Verification status

Core Blender/Pillow rendering has been exercised locally. Three.js and Manim are experimental optional adapters: source and launch paths are included, but a complete live render was not verified in the current build environment because Chromium and Manim runtime dependencies could not be installed. ComfyUI, Piper and Whisper adapters have mocked or local component checks, and actual model inference requires separately licensed weights and local dependencies.

Use local assets with appropriate consent. Optional integrations are independently installed and licensed, and performance depends on the selected models and hardware.
