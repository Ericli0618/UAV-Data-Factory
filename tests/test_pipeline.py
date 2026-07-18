import tempfile
import unittest
import struct
from pathlib import Path

from app.pipeline import Box, JobManager


class PipelineTests(unittest.TestCase):
    def test_yolo_label(self):
        box = Box(1, "broken", 0.5, 0.4, 0.1, 0.2)
        self.assertEqual(box.yolo(), "1 0.500000 0.400000 0.100000 0.200000")

    def test_mask_matches_size(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "mask.png"
            JobManager._make_mask(path, 320, 240, Box(0, "x", 0.5, 0.5, 0.2, 0.2), "ellipse")
            raw = path.read_bytes()
            self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", raw[16:24]), (320, 240))
            self.assertGreater(len(raw), 100)

    def test_binding(self):
        workflow = {"6": {"inputs": {"text": "old"}}}
        JobManager._set_binding(workflow, {"node": "6", "input": "text"}, "new")
        self.assertEqual(workflow["6"]["inputs"]["text"], "new")

    def test_runninghub_validation_does_not_require_workflow_json(self):
        JobManager._validate({
            "backend": "runninghub",
            "runninghub_url": "https://www.runninghub.cn",
            "runninghub_api_key": "secret",
            "workflow_id": "123",
            "bindings": {},
            "samples": 1,
            "width": 512,
            "height": 512,
            "classes": ["defect"],
        })


if __name__ == "__main__":
    unittest.main()
