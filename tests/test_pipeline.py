"""Real FFmpeg integration tests using small local media and generated typography."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest
import wave


ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.home = Path(self.folder.name)
        self.env = dict(os.environ, REELWEAVE_HOME=self.folder.name)
        self.call("doctor")

    def call(self, *args, ok=True):
        result = subprocess.run([PY, str(ROOT / "reelweave.py"), *args], cwd=ROOT,
                                env=self.env, text=True, capture_output=True, timeout=90)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def render(self, request):
        p = self.home / "request.json"
        p.write_text(json.dumps(request), encoding="utf-8")
        return self.call("render", str(p))["job"]

    def test_video_cache_and_subtitles(self):
        request = {"brand": "TEST", "quality": "draft", "format": "square", "fps": 24,
                   "shots": [{"kind": "type", "text": "Hello from ReelWeave", "seconds": 1}]}
        initial = self.call("wait", self.render(request))
        self.assertEqual(initial["status"], "completed")
        self.assertEqual(initial["verified"], {"width":360, "height":360, "fps":24,
                                              "frames":24, "codec":"h264"})
        self.assertTrue(Path(initial["video"]).is_file())
        self.assertIn("00:00:00,000 --> 00:00:01,000", Path(initial["captions"]).read_text())
        second = self.call("wait", self.render(request))
        self.assertEqual(second["cached_shots"], 1)
        self.assertEqual(second["verified"], initial["verified"])

    def test_cancellation(self):
        request = {"script": "Simple typography.", "quality":"preview", "seconds": 20}
        job = self.render(request)
        self.call("cancel", job)
        final = self.call("wait", job, ok=False)
        self.assertEqual(final["status"], "cancelled")

    def test_image_and_supplied_audio(self):
        from PIL import Image
        asset_dir = self.home / "assets"
        Image.new("RGB", (64, 64), (255, 90, 0)).save(asset_dir / "image.png")
        with wave.open(str(asset_dir / "silence.wav"), "wb") as wav:
            wav.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            wav.writeframes(bytes(48000 // 5 * 2))
        request = {"format":"vertical", "fps":25, "audio":"silence.wav", "captions":True,
                   "shots":[{"kind":"image","asset":"image.png","seconds":1,"text":"Image test"}]}
        final = self.call("wait", self.render(request))
        self.assertEqual(final["verified"]["frames"], 25)
        streams = subprocess.check_output([shutil.which("ffprobe"), "-v", "error",
                      "-show_entries", "stream=codec_type,codec_name,duration", "-of", "json",
                      final["video"]], text=True)
        audio = next(s for s in json.loads(streams)["streams"] if s["codec_type"] == "audio")
        self.assertEqual(audio["codec_name"], "aac")
        self.assertAlmostEqual(float(audio["duration"]), 1.0, places=2)

    def test_invalid_asset_and_job(self):
        error = self.call("rpc", "plan_video", json.dumps({
            "shots": [{"kind":"image","text":"Untrusted asset","asset":"../secret.png"}]}), ok=False)
        self.assertIn("error", error)
        self.assertIn("error", self.call("status", "../../etc", ok=False))


if __name__ == "__main__":
    unittest.main()
