import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import run


class ClientTests(unittest.TestCase):
    def test_busy(self):
        with patch.object(run, "api") as api:
            api.return_value.json.return_value = {"queue_running": [1]}
            with self.assertRaises(RuntimeError):
                run.idle()

    @patch.object(run, "validate_graph")
    def test_roundtrip(self, validate):
        job = "12345678-1234-4234-9234-123456789012"
        uploads = []
        data = b"0000ftypmp42"

        def server(path, **kw):
            if path == "/queue":
                result = dict(queue_running=[], queue_pending=[])
            elif path == "/upload/image":
                name, stream = kw["files"]["image"]
                self.assertEqual(stream.read(), b"example")
                uploads.append(name)
                result = dict(name=name)
            elif path == "/object_info":
                result = {n["class_type"]: {} for n in run.build_reference_graph(cfg)[0].values()}
            elif path == "/prompt":
                graph = kw["json"]["prompt"]
                self.assertEqual(graph["401"]["inputs"]["file"], uploads[2])
                result = dict(prompt_id=job)
            elif path == "/history/" + job:
                entry = dict(filename="out.mp4", type="output", subfolder="h3_swap")
                result = {job: {"outputs": {"92": {"images": [entry]}}}}
            elif path == "/view":
                return Mock(content=data)
            else:
                self.fail(path)
            response = Mock()
            response.json.return_value = result
            return response

        cfg = json.loads(Path(__file__).with_name("scene.json").read_text(encoding="utf8"))
        with tempfile.TemporaryDirectory() as tmp, patch.object(run, "api", server):
            folder = Path(tmp)
            for ref in cfg["images"] + cfg["videos"]:
                (folder / ref["file"]).write_bytes(b"example")
            old = Path.cwd()
            try:
                os.chdir(folder)
                run.fetch(run.submit(cfg, folder))
                self.assertEqual(Path(job + ".mp4").read_bytes(), data)
                validate.assert_called_once()
            finally:
                os.chdir(old)
