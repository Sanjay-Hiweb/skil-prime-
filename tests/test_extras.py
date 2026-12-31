"""No weights or external services required. FFmpeg runs against synthetic PCM."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import wave

from renderers import extras


class Extras(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.scene = self.root / "scene.json"
        self.scene.write_text(json.dumps({"text": 'violet "sunset"', "workflow": "ignored"}))
        self.graph = self.root / "graph.json"
        self.graph.write_text(json.dumps({
            "1": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{prompt}}"}},
            "2": {"class_type": "SaveImage", "inputs": {"filename_prefix": "{{prompt}}"}}
        }))
        env = patch.dict(os.environ, REELWEAVE_COMFY_WORKFLOW=str(self.graph))
        env.start()
        self.addCleanup(env.stop)

    def test_comfy_does_not_trust_client_workflows(self):
        with patch.dict(os.environ, REELWEAVE_COMFY_WORKFLOW=""), patch.object(extras, "request") as req:
            with self.assertRaises(ValueError):
                extras.comfy(self.scene)
            req.assert_not_called()

    def test_comfy_does_not_follow_redirects(self):
        with patch.object(extras.http.client, "HTTPConnection") as http:
            http.return_value.getresponse.return_value.status = 302
            with self.assertRaises(RuntimeError):
                extras.request("/prompt", {"prompt": {}})
            http.assert_called_once_with("127.0.0.1", 8188, timeout=30)
            self.assertEqual(http.return_value.request.call_count, 1)

    def test_comfy_substitution_and_download(self):
        graph = extras.workflow('violet "sunset"')
        self.assertEqual(graph["1"]["inputs"]["text"], 'violet "sunset"')
        self.assertEqual(graph["2"]["inputs"]["filename_prefix"], "{{prompt}}")
        png = b"\x89PNG\r\n\x1a\n" + bytes(16)
        with patch.object(extras, "request", side_effect=[
            {"prompt_id": "ab"},
            {"ab": {"outputs": {"2": {"images": [{"type": "output", "filename": "a b.png"}]}}}},
            png,
        ]) as http:
            extras.comfy(self.scene)
            self.assertEqual(http.call_args_list[0].args[1], {"prompt": graph})
            self.assertIn("filename=a+b.png", http.call_args_list[-1].args[0])
            self.assertEqual((self.root / "generated.png").read_bytes(), png)

    def test_failure_never_replaces_a_previous_image(self):
        with patch.object(extras, "request", side_effect=[
                {"prompt_id": "abc"}, {"abc": {"status": {"status_str": "error"}}}]):
            with self.assertRaises(RuntimeError):
                extras.comfy(self.scene)
        self.assertFalse((self.root / "generated.png").exists())

    def test_no_whisper_auto_download(self):
        with patch.dict(os.environ, REELWEAVE_WHISPER_MODEL="turbo"), patch.object(
                extras.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                extras.transcribe(self.scene, self.root / "out.srt")
            run.assert_not_called()

    def test_whisper_uses_local_checkpoint(self):
        model = self.root / "model.pt"
        model.touch()
        target = self.root / "captions.srt"

        def stub(cmd, **kw):
            self.assertEqual(cmd[cmd.index("--model") + 1], str(model.resolve()))
            folder = Path(cmd[cmd.index("--output_dir") + 1])
            (folder / "scene.srt").write_text("1\n00:00:00,000 --> 00:00:00,750\nHello\n")

        with patch.dict(os.environ, REELWEAVE_WHISPER_MODEL=str(model)), patch.object(
                extras, "executable", return_value="whisper"), patch.object(
                    extras.subprocess, "run", side_effect=stub):
            extras.transcribe(self.scene, target)
            self.assertIn("Hello", target.read_text())
            with self.assertRaises(ValueError):
                extras.transcribe(self.scene, target)

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires ffmpeg")
    def test_sample_accurate_voice_with_gaps_and_retiming(self):
        model = self.root / "model.onnx"
        model.touch()
        model.with_suffix(".onnx.json").write_text('{"phoneme_type":"espeak"}')

        def dummy_voice(_model, text, wav):
            with wave.open(str(wav), "wb") as f:
                f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                # Both short and long phrases. The latter must speed up.
                f.writeframes(b"\x01\x05" * (1600 if text == "short" else 9600))

        for fps in [24, 25, 30]:
            timeline = self.root / "timeline.json"
            timeline.write_text(json.dumps({
                "frames": fps * 2, "fps": fps,
                "shots": [{"start": 1, "frames": 10, "text": "short"},
                          {"start": fps, "frames": 12, "text": "long"},
                          {"start": fps + 12, "frames": 1, "text": ""}]
            }))
            with patch.object(extras, "speak", side_effect=dummy_voice):
                extras.voice(timeline, model)
            with wave.open(str(self.root / "voice.wav")) as audio:
                self.assertEqual(audio.getnframes(), 2 * extras.RATE)
                self.assertEqual(audio.getframerate(), extras.RATE)
                pcm = audio.readframes(audio.getnframes())
                step = 2 * extras.RATE // fps
                self.assertFalse(any(pcm[:step]))
                self.assertTrue(any(pcm[step:step*11]))
                self.assertFalse(any(pcm[step*11:step*fps]))
                self.assertTrue(any(pcm[step*fps:step*(fps+12)]))
                self.assertFalse(any(pcm[step*(fps+12):]))
