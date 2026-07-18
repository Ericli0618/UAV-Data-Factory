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


class RunningHubError(RuntimeError):
    pass


class RunningHubClient:
    def __init__(self, base_url: str, api_key: str, timeout: int = 300) -> None:
        parsed = urllib.parse.urlsplit(base_url.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise RunningHubError("RunningHub地址无效，应类似 https://www.runninghub.cn")
        # Users often paste their workspace workflow URL. API calls only need
        # the site origin; workflowId is supplied separately.
        self.base_url = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
        self.api_key = api_key.strip()
        self.timeout = timeout
        if not self.api_key:
            raise RunningHubError("RunningHub API Key不能为空")

    def _json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(
            self.base_url + path,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RunningHubError(f"RunningHub HTTP {exc.code}: {detail[:500]}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RunningHubError(f"RunningHub请求失败: {exc}") from exc
        return result

    def upload(self, path: Path) -> str:
        boundary = "----uavfactory" + uuid.uuid4().hex
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        prefix = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
            f"filename=\"{path.name}\"\r\nContent-Type: {content_type}\r\n\r\n"
        ).encode()
        body = prefix + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        request = urllib.request.Request(
            self.base_url + "/openapi/v2/media/upload/binary",
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RunningHubError(f"RunningHub上传失败 HTTP {exc.code}: {detail[:500]}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RunningHubError(f"RunningHub上传失败: {exc}") from exc
        if result.get("code") not in (None, 0):
            raise RunningHubError(f"RunningHub上传失败: {result.get('message') or result}")
        data = result.get("data") or {}
        url = data.get("download_url") or data.get("downloadUrl") or data.get("fileName")
        if not url:
            raise RunningHubError(f"上传响应中没有文件URL: {result}")
        return str(url)

    def submit(
        self,
        workflow_id: str,
        node_info_list: list[dict[str, Any]],
        instance_type: str = "default",
        use_personal_queue: bool = False,
    ) -> str:
        result = self._json(
            f"/openapi/v2/run/workflow/{workflow_id}",
            {
                "addMetadata": True,
                "nodeInfoList": node_info_list,
                "instanceType": instance_type,
                "usePersonalQueue": use_personal_queue,
            },
        )
        if result.get("code") not in (None, 0):
            raise RunningHubError(f"任务提交失败: {result.get('message') or result.get('msg') or result}")
        data = result.get("data") if isinstance(result.get("data"), dict) else result
        task_id = data.get("taskId")
        if not task_id:
            raise RunningHubError(f"提交响应中没有taskId: {result}")
        return str(task_id)

    def wait_for_result(self, task_id: str, poll_seconds: float = 2.0) -> dict[str, Any]:
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            result = self._json("/openapi/v2/query", {"taskId": task_id})
            data = result.get("data") if isinstance(result.get("data"), dict) else result
            status = str(data.get("status", "")).upper()
            if status == "SUCCESS":
                outputs = data.get("results") or []
                if not outputs:
                    raise RunningHubError("任务成功但没有返回输出文件")
                return outputs[0]
            if status in {"FAILED", "FAILURE", "ERROR", "CANCELED", "CANCELLED"}:
                code = data.get("errorCode", "")
                message = data.get("errorMessage", "") or data.get("message", "")
                raise RunningHubError(f"任务失败 [{code}]: {message}")
            time.sleep(poll_seconds)
        raise RunningHubError(f"RunningHub任务等待超过{self.timeout}秒")

    def download(self, output: dict[str, Any], destination: Path) -> None:
        url = output.get("url") or output.get("fileUrl")
        if not url:
            raise RunningHubError(f"结果中没有下载URL: {output}")
        try:
            request = urllib.request.Request(str(url), headers={"User-Agent": "UAVDataFactory/0.2"})
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                destination.write_bytes(response.read())
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RunningHubError(f"结果下载失败: {exc}") from exc
