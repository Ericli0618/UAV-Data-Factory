from __future__ import annotations

import json
import mimetypes
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any


class ComfyError(RuntimeError):
    pass


class ComfyClient:
    def __init__(self, base_url: str, timeout: int = 120) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.client_id = str(uuid.uuid4())

    def _json(self, method: str, path: str, payload: Any | None = None) -> Any:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path,
            data=body,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ComfyError(f"ComfyUI request failed: {exc}") from exc

    def health(self) -> dict[str, Any]:
        return self._json("GET", "/system_stats")

    def upload_image(self, path: Path, subfolder: str = "uav_factory") -> str:
        boundary = "----uavfactory" + uuid.uuid4().hex
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        parts = [
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"subfolder\"\r\n\r\n{subfolder}\r\n".encode(),
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n".encode(),
            (
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; "
                f"filename=\"{path.name}\"\r\nContent-Type: {content_type}\r\n\r\n"
            ).encode(),
            path.read_bytes(),
            f"\r\n--{boundary}--\r\n".encode(),
        ]
        request = urllib.request.Request(
            self.base_url + "/upload/image",
            data=b"".join(parts),
            method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ComfyError(f"Mask upload failed: {exc}") from exc
        folder = result.get("subfolder", subfolder)
        return f"{folder}/{result.get('name', path.name)}".replace("\\", "/")

    def submit(self, workflow: dict[str, Any]) -> str:
        result = self._json("POST", "/prompt", {"prompt": workflow, "client_id": self.client_id})
        if result.get("node_errors"):
            raise ComfyError(f"Workflow node errors: {result['node_errors']}")
        prompt_id = result.get("prompt_id")
        if not prompt_id:
            raise ComfyError("ComfyUI did not return a prompt_id")
        return str(prompt_id)

    def wait_for_outputs(self, prompt_id: str, poll_seconds: float = 1.0) -> list[dict[str, str]]:
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            history = self._json("GET", f"/history/{urllib.parse.quote(prompt_id)}")
            entry = history.get(prompt_id)
            if entry:
                status = entry.get("status", {})
                if status.get("status_str") == "error":
                    raise ComfyError(f"Generation failed: {status.get('messages', [])}")
                images: list[dict[str, str]] = []
                for output in entry.get("outputs", {}).values():
                    images.extend(output.get("images", []))
                if images:
                    return images
            time.sleep(poll_seconds)
        raise ComfyError(f"Generation timed out after {self.timeout}s")

    def download(self, image: dict[str, str], destination: Path) -> None:
        query = urllib.parse.urlencode(
            {
                "filename": image["filename"],
                "subfolder": image.get("subfolder", ""),
                "type": image.get("type", "output"),
            }
        )
        try:
            with urllib.request.urlopen(self.base_url + "/view?" + query, timeout=self.timeout) as response:
                destination.write_bytes(response.read())
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ComfyError(f"Output download failed: {exc}") from exc

