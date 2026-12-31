"""Integration tests using the real Blood executable over MCP stdio."""
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = {"video_doctor", "plan_video", "render_video", "video_status", "cancel_video"}


class Client:
    def __init__(self, env):
        self.errors = tempfile.TemporaryFile()
        self.process = subprocess.Popen(
            [sys.executable, str(ROOT / "launch.py")], cwd=ROOT, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors,
            text=True, encoding="utf-8", bufsize=1,
        )
        self.responses = queue.Queue()
        self.request_id = 0
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        for line in self.process.stdout:
            self.responses.put(line)
        self.responses.put(None)

    def send(self, data):
        self.process.stdin.write(json.dumps(data, ensure_ascii=False) + "\n")
        self.process.stdin.flush()

    def rpc(self, method, params=None):
        self.request_id += 1
        request = {"jsonrpc": "2.0", "id": self.request_id, "method": method}
        if params is not None:
            request["params"] = params
        self.send(request)
        try:
            reply = self.responses.get(timeout=45)
        except queue.Empty as exc:
            raise AssertionError(f"Timed out on {method}") from exc
        if reply is None:
            self.errors.seek(0)
            raise AssertionError(f"MCP exited on {method}: {self.errors.read().decode(errors='replace')}")
        result = json.loads(reply)
        assert result["id"] == self.request_id, result
        return result

    def initialize(self):
        response = self.rpc("initialize", {"protocolVersion": "2025-11-25",
                            "capabilities": {}, "clientInfo": {"name": "tests", "version": "1"}})
        assert response["result"]["serverInfo"]["name"] == "reelweave", response
        assert response["result"]["protocolVersion"] == "2025-11-25", response
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call(self, name, arguments, expect_error=False):
        result = self.rpc("tools/call", {"name": name, "arguments": arguments})
        if expect_error:
            assert "error" in result or result["result"].get("isError"), result
            return result
        result = result["result"]
        assert not result.get("isError"), result
        payload = json.loads(result["content"][0]["text"])
        # Preserve both the model-readable fallback and MCP structured results.
        assert result["structuredContent"] == payload, result
        return payload

    def close(self):
        self.process.stdin.close()
        try:
            rc = self.process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
            raise AssertionError("Server did not exit on EOF")
        finally:
            self.reader.join(timeout=2)
            self.process.stdout.close()
            self.errors.close()
        assert rc == 0, rc


@unittest.skipUnless(shutil.which("blood"), "Blood compiler not on PATH")
class MCPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="reelweave-mcp-test-")
        cls.env = {**os.environ, "REELWEAVE_HOME": cls.tmp.name}
        config = subprocess.run([sys.executable, str(ROOT / "launch.py"), "--setup"],
                                cwd=ROOT, env=cls.env, capture_output=True, text=True, timeout=180)
        if config.returncode != 0:
            raise AssertionError(config.stderr)
        cls.config = json.loads(config.stdout)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.client = Client(self.env)
        self.addCleanup(self.client.close)

    def test_legacy_tool_catalog_and_real_timeline(self):
        self.client.initialize()
        tools = self.client.rpc("tools/list")["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, TOOLS)
        annotations = {t["name"]: t["annotations"] for t in tools}
        self.assertTrue(annotations["plan_video"]["readOnlyHint"])
        self.assertFalse(annotations["render_video"]["readOnlyHint"])
        self.assertIn("mcpServers", self.config)
        self.assertIsInstance(self.client.call("video_doctor", {}), dict)
        plan = self.client.call("plan_video", {
            "script": "ನಮಸ್ಕಾರ. Hello.", "seconds": 2, "fps": 24, "format": "wide",
        })
        self.assertEqual(plan["frames"], 48)
        self.assertEqual((plan["width"], plan["height"]), (640, 360))
        self.assertEqual([shot["start"] for shot in plan["shots"]], [0, 24])
        self.assertIn("ನಮಸ್ಕಾರ", plan["shots"][0]["text"])
        self.client.call("plan_video", {"script": "Oops.", "fps": 0}, expect_error=True)
        self.client.call("plan_video", {
            "shots": [{"kind": "image", "text": "Forbidden path", "asset": "../test.png"}],
        }, expect_error=True)
        self.client.call("plan_video", {"script": "A" * 12001}, expect_error=True)
        self.client.call("video_status", {"job": "f" * 16}, expect_error=True)
        self.assertIn("result", self.client.rpc("ping"))

    def test_modern_discovery(self):
        meta = {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
                          "io.modelcontextprotocol/clientCapabilities": {}}}
        discover = self.client.rpc("server/discover", meta)["result"]
        self.assertIn("2026-07-28", discover["supportedVersions"])
        tools = self.client.rpc("tools/list", meta)["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, TOOLS)
        result = self.client.rpc("tools/call", {
            **meta, "name": "plan_video", "arguments": {"script": "Hello.", "seconds": 1},
        })["result"]
        self.assertEqual(result["resultType"], "complete")
        self.assertEqual(result["structuredContent"]["frames"], 24)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg not on PATH")
    def test_render_status_and_cancel(self):
        self.client.initialize()
        job = self.client.call("render_video", {
            "shots": [{"kind": "type", "text": "Hello from ReelWeave", "seconds": 1}],
            "quality": "draft", "format": "wide", "fps": 24,
        })["job"]
        for _ in range(120):
            state = self.client.call("video_status", {"job": job})
            if state["status"] in {"completed", "failed", "cancelled"}:
                break
            time.sleep(.5)
        self.assertEqual(state["status"], "completed", state)
        video = Path(state["video"])
        self.assertTrue(video.is_file())
        info = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_streams", "-count_frames", "-of", "json", str(video)], text=True)
        stream = json.loads(info)["streams"][0]
        self.assertEqual(int(stream["nb_read_frames"]), 24)
        self.assertEqual((stream["width"], stream["height"]), (640, 360))
        job = self.client.call("render_video", {
            "shots": [{"kind": "type", "text": "Cancel this render", "seconds": 30}],
            "quality": "preview", "format": "wide", "fps": 24,
        })["job"]
        self.client.call("cancel_video", {"job": job})
        for _ in range(120):
            state = self.client.call("video_status", {"job": job})
            if state["status"] in {"completed", "failed", "cancelled"}:
                break
            time.sleep(.5)
        self.assertEqual(state["status"], "cancelled", state)


if __name__ == "__main__":
    unittest.main()
