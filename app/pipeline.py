from __future__ import annotations

import copy
import hashlib
import json
import random
import struct
import sys
import threading
import traceback
import uuid
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .comfy import ComfyClient
from .runninghub import RunningHubClient


ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
JOBS_ROOT = ROOT / "data" / "jobs"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def workflow_hash(workflow: dict[str, Any]) -> str:
    raw = json.dumps(workflow, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


@dataclass
class Box:
    class_id: int
    class_name: str
    x: float
    y: float
    width: float
    height: float

    def yolo(self) -> str:
        return f"{self.class_id} {self.x:.6f} {self.y:.6f} {self.width:.6f} {self.height:.6f}"


class JobManager:
    def __init__(self) -> None:
        JOBS_ROOT.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def list_jobs(self) -> list[dict[str, Any]]:
        jobs = []
        for path in JOBS_ROOT.glob("*/job.json"):
            try:
                jobs.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
        return sorted(jobs, key=lambda item: item.get("created_at", ""), reverse=True)

    def get(self, job_id: str) -> dict[str, Any] | None:
        path = JOBS_ROOT / job_id / "job.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def create(self, config: dict[str, Any]) -> dict[str, Any]:
        self._validate(config)
        runtime_config = copy.deepcopy(config)
        job_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
        folder = JOBS_ROOT / job_id
        for name in ("images", "labels", "masks", "manifests"):
            (folder / name).mkdir(parents=True, exist_ok=True)
        job = {
            "id": job_id,
            "status": "queued",
            "created_at": utc_now(),
            "updated_at": utc_now(),
            "total": int(config["samples"]),
            "completed": 0,
            "accepted": 0,
            "failed": 0,
            "errors": [],
        }
        stored_config = copy.deepcopy(config)
        if stored_config.get("runninghub_api_key"):
            stored_config["runninghub_api_key"] = "***REDACTED***"
        write_json(folder / "config.json", stored_config)
        write_json(folder / "job.json", job)
        threading.Thread(target=self._run, args=(job_id, runtime_config), daemon=True).start()
        return job

    def _save_job(self, job_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            job = self.get(job_id) or {"id": job_id}
            job.update(changes)
            job["updated_at"] = utc_now()
            write_json(JOBS_ROOT / job_id / "job.json", job)
            return job

    @staticmethod
    def _validate(config: dict[str, Any]) -> None:
        backend = config.get("backend", "comfy")
        required = ("bindings", "samples", "width", "height", "classes")
        if backend == "runninghub":
            required += ("runninghub_url", "runninghub_api_key", "workflow_id")
        else:
            required += ("comfy_url", "workflow")
        missing = [key for key in required if key not in config]
        if missing:
            raise ValueError("Missing fields: " + ", ".join(missing))
        if backend != "runninghub" and (not isinstance(config["workflow"], dict) or not config["workflow"]):
            raise ValueError("workflow must be a non-empty API-format object")
        if not 1 <= int(config["samples"]) <= 10000:
            raise ValueError("samples must be between 1 and 10000")
        if not config["classes"]:
            raise ValueError("At least one defect class is required")

    @staticmethod
    def _set_binding(workflow: dict[str, Any], binding: dict[str, str] | None, value: Any) -> None:
        if not binding:
            return
        node, input_name = str(binding["node"]), binding["input"]
        if node not in workflow:
            raise ValueError(f"Binding references missing node {node}")
        workflow[node].setdefault("inputs", {})[input_name] = value

    @staticmethod
    def _sample_box(rng: random.Random, config: dict[str, Any]) -> Box:
        classes = config["classes"]
        class_id = rng.randrange(len(classes))
        size = config.get("defect_size", {"min": 0.02, "max": 0.10})
        low, high = float(size.get("min", 0.02)), float(size.get("max", 0.10))
        width = rng.uniform(low, high)
        height = rng.uniform(low, high)
        margin_x, margin_y = width / 2, height / 2
        return Box(
            class_id,
            str(classes[class_id]),
            rng.uniform(margin_x, 1 - margin_x),
            rng.uniform(margin_y, 1 - margin_y),
            width,
            height,
        )

    @staticmethod
    def _make_mask(path: Path, width: int, height: int, box: Box, shape: str) -> None:
        left = int((box.x - box.width / 2) * width)
        top = int((box.y - box.height / 2) * height)
        right = int((box.x + box.width / 2) * width)
        bottom = int((box.y + box.height / 2) * height)
        center_x, center_y = (left + right) / 2, (top + bottom) / 2
        radius_x, radius_y = max((right - left) / 2, 1), max((bottom - top) / 2, 1)
        rows = []
        for y in range(height):
            row = bytearray(width)
            for x in range(max(0, left), min(width, right + 1)):
                if top <= y <= bottom:
                    inside = shape == "rectangle" or (
                        ((x - center_x) / radius_x) ** 2 + ((y - center_y) / radius_y) ** 2 <= 1
                    )
                    if inside:
                        row[x] = 255
            rows.append(b"\x00" + bytes(row))  # PNG filter type 0

        def chunk(kind: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

        png = b"\x89PNG\r\n\x1a\n"
        png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
        png += chunk(b"IDAT", zlib.compress(b"".join(rows), 6))
        png += chunk(b"IEND", b"")
        path.write_bytes(png)

    def _run(self, job_id: str, config: dict[str, Any]) -> None:
        folder = JOBS_ROOT / job_id
        self._save_job(job_id, {"status": "running", "started_at": utc_now()})
        backend = config.get("backend", "comfy")
        timeout = int(config.get("timeout", 300))
        client = ComfyClient(config["comfy_url"], timeout) if backend == "comfy" else None
        runninghub = RunningHubClient(config["runninghub_url"], config["runninghub_api_key"], timeout) if backend == "runninghub" else None
        base_seed = int(config.get("base_seed", random.SystemRandom().randrange(2**31)))
        wf_hash = workflow_hash(config["workflow"]) if backend == "comfy" else hashlib.sha256(str(config["workflow_id"]).encode()).hexdigest()
        errors: list[str] = []
        accepted = 0

        for index in range(int(config["samples"])):
            seed = base_seed + index
            rng = random.Random(seed)
            stem = f"{index:06d}"
            try:
                box = self._sample_box(rng, config)
                mask_path = folder / "masks" / f"{stem}.png"
                self._make_mask(mask_path, int(config["width"]), int(config["height"]), box, config.get("mask_shape", "ellipse"))

                bindings = config["bindings"]
                positive = str(config.get("positive_prompt", "")).format(defect=box.class_name)
                negative = str(config.get("negative_prompt", ""))
                has_mask_binding = bool(bindings.get("mask"))
                if backend == "runninghub":
                    node_info: list[dict[str, Any]] = []
                    values = {"positive_prompt": positive, "negative_prompt": negative, "seed": seed}
                    if has_mask_binding:
                        values["mask"] = runninghub.upload(mask_path)  # type: ignore[union-attr]
                    for key, value in values.items():
                        binding = bindings.get(key)
                        if binding:
                            node_info.append({"nodeId": str(binding["node"]), "fieldName": binding["input"], "fieldValue": value})
                    prompt_id = runninghub.submit(  # type: ignore[union-attr]
                        str(config["workflow_id"]), node_info, config.get("instance_type", "default"), bool(config.get("use_personal_queue", False))
                    )
                    output = runninghub.wait_for_result(prompt_id)  # type: ignore[union-attr]
                    output_type = str(output.get("outputType") or "png").lower().lstrip(".")
                    suffix = output_type if output_type in {"png", "jpg", "jpeg", "webp"} else "png"
                    image_path = folder / "images" / f"{stem}.{suffix}"
                    runninghub.download(output, image_path)  # type: ignore[union-attr]
                else:
                    image_path = folder / "images" / f"{stem}.png"
                    workflow = copy.deepcopy(config["workflow"])
                    self._set_binding(workflow, bindings.get("positive_prompt"), positive)
                    self._set_binding(workflow, bindings.get("negative_prompt"), negative)
                    self._set_binding(workflow, bindings.get("seed"), seed)
                    if has_mask_binding:
                        uploaded_mask = client.upload_image(mask_path)  # type: ignore[union-attr]
                        self._set_binding(workflow, bindings["mask"], uploaded_mask)
                    prompt_id = client.submit(workflow)  # type: ignore[union-attr]
                    outputs = client.wait_for_outputs(prompt_id)  # type: ignore[union-attr]
                    client.download(outputs[0], image_path)  # type: ignore[union-attr]

                checks = self._quality_checks(image_path, box, seed)
                is_accepted = all(checks.values())
                if is_accepted:
                    accepted += 1
                (folder / "labels" / f"{stem}.txt").write_text(box.yolo() + "\n", encoding="utf-8")
                write_json(
                    folder / "manifests" / f"{stem}.json",
                    {
                        "image": image_path.name,
                        "mask": mask_path.name,
                        "annotation_source": "generation_mask" if has_mask_binding else "planned_weak_label",
                        "class": box.class_name,
                        "box_yolo": [box.class_id, box.x, box.y, box.width, box.height],
                        "seed": seed,
                        "positive_prompt": positive,
                        "negative_prompt": negative,
                        "workflow_sha256": wf_hash,
                        "backend": backend,
                        "comfy_prompt_id": prompt_id,
                        "quality_checks": checks,
                        "accepted": is_accepted,
                        "created_at": utc_now(),
                    },
                )
            except Exception as exc:  # keep the batch running and report per-sample failures
                errors.append(f"sample {index}: {exc}")
                write_json(folder / "manifests" / f"{stem}.error.json", {"error": str(exc), "trace": traceback.format_exc()})

            self._save_job(
                job_id,
                {
                    "completed": index + 1,
                    "accepted": accepted,
                    "failed": len(errors),
                    "errors": errors[-20:],
                },
            )

        status = "completed" if not errors else ("failed" if accepted == 0 else "completed_with_errors")
        self._save_job(job_id, {"status": status, "finished_at": utc_now()})

    @staticmethod
    def _quality_checks(image_path: Path, box: Box, seed: int) -> dict[str, bool]:
        try:
            header = image_path.read_bytes()[:12]
            known_format = header.startswith(b"\x89PNG\r\n\x1a\n") or header.startswith(b"\xff\xd8\xff") or header[:4] in (b"RIFF", b"II*\x00", b"MM\x00*")
            valid_image = known_format and image_path.stat().st_size > 1024
        except (OSError, ValueError):
            valid_image = False
        return {
            "image_decodable": valid_image,
            "box_in_bounds": 0 < box.x < 1 and 0 < box.y < 1 and box.width > 0 and box.height > 0,
            "seed_valid": seed >= 0,
        }
