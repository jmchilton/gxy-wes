"""A thin ``requests`` wrapper around Galaxy's GA4GH WES endpoints.

The client intentionally depends on nothing but :mod:`requests`. It covers the
WES wire protocol (``service-info``, run submission, status, run log, tasks,
cancel) plus the handful of native Galaxy calls needed to stage an input dataset
and read job stdout/stderr -- WES has no data-staging endpoint of its own.
"""

import json
from typing import (
    Any,
    Optional,
)

import requests

WES_PREFIX = "ga4gh/wes/v1"

# WES run states that mean "stop polling".
TERMINAL_STATES = frozenset({"COMPLETE", "EXECUTOR_ERROR", "SYSTEM_ERROR", "CANCELED"})
# Terminal states that indicate the run did not succeed.
FAILURE_STATES = frozenset({"EXECUTOR_ERROR", "SYSTEM_ERROR", "CANCELED"})


class WesError(Exception):
    """Raised when the server returns a non-2xx response."""

    #: HTTP status code of the failed response, when available.
    status_code: Optional[int] = None


def detect_workflow_type(workflow_text: str) -> str:
    """Guess the Galaxy WES ``workflow_type`` from a workflow document.

    Returns ``gx_workflow_format2`` for Format2 (``class: GalaxyWorkflow``) or
    ``gx_workflow_ga`` for native ``.ga`` workflows. Galaxy re-validates the type
    against the uploaded content, so this only needs to be approximately right.
    """
    text = workflow_text.lstrip()
    if text.startswith("{"):
        try:
            parsed = json.loads(workflow_text)
        except ValueError:
            parsed = {}
        if isinstance(parsed, dict) and parsed.get("class") == "GalaxyWorkflow":
            return "gx_workflow_format2"
        return "gx_workflow_ga"
    # YAML-ish: Format2 documents declare ``class: GalaxyWorkflow``.
    if "class: GalaxyWorkflow" in workflow_text or "class: 'GalaxyWorkflow'" in workflow_text:
        return "gx_workflow_format2"
    return "gx_workflow_ga"


class WesClient:
    """Minimal Galaxy GA4GH WES client."""

    def __init__(self, galaxy_url: str, api_key: Optional[str] = None, timeout: float = 60.0) -> None:
        self.galaxy_url = galaxy_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.session = requests.Session()

    # -- low level ---------------------------------------------------------

    def _headers(self, authenticated: bool = True) -> dict[str, str]:
        headers: dict[str, str] = {}
        if authenticated and self.api_key:
            headers["x-api-key"] = self.api_key
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        authenticated: bool = True,
        **kwargs: Any,
    ) -> requests.Response:
        url = f"{self.galaxy_url}/{path.lstrip('/')}"
        response = self.session.request(
            method,
            url,
            headers=self._headers(authenticated),
            timeout=self.timeout,
            **kwargs,
        )
        if not response.ok:
            message = response.text
            try:
                body = response.json()
                message = body.get("err_msg", message)
            except ValueError:
                pass
            error = WesError(f"{method} {url} -> HTTP {response.status_code}: {message}")
            error.status_code = response.status_code
            raise error
        return response

    # -- WES wire protocol -------------------------------------------------

    def service_info(self) -> dict[str, Any]:
        return self._request("GET", f"{WES_PREFIX}/service-info", authenticated=False).json()

    def submit_run(
        self,
        *,
        workflow_type: str,
        workflow_type_version: str = "1.0.0",
        workflow_path: Optional[str] = None,
        workflow_url: Optional[str] = None,
        params: Optional[dict[str, Any]] = None,
        engine_parameters: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Submit a workflow run, returning ``{"run_id": ...}``."""
        if not workflow_path and not workflow_url:
            raise ValueError("Provide either workflow_path or workflow_url")

        data: dict[str, str] = {
            "workflow_type": workflow_type,
            "workflow_type_version": workflow_type_version,
        }
        if params is not None:
            data["workflow_params"] = json.dumps(params)
        if engine_parameters is not None:
            data["workflow_engine_parameters"] = json.dumps(engine_parameters)
        if workflow_url is not None:
            data["workflow_url"] = workflow_url

        files = None
        opened = None
        try:
            if workflow_path is not None:
                opened = open(workflow_path, "rb")
                files = {"workflow_attachment": (workflow_path.split("/")[-1], opened)}
            return self._request("POST", f"{WES_PREFIX}/runs", data=data, files=files).json()
        finally:
            if opened is not None:
                opened.close()

    def list_runs(self, page_size: int = 10, page_token: Optional[str] = None) -> dict[str, Any]:
        query: dict[str, Any] = {"page_size": page_size}
        if page_token:
            query["page_token"] = page_token
        return self._request("GET", f"{WES_PREFIX}/runs", params=query).json()

    def get_run(self, run_id: str) -> dict[str, Any]:
        return self._request("GET", f"{WES_PREFIX}/runs/{run_id}").json()

    def get_run_status(self, run_id: str) -> dict[str, Any]:
        return self._request("GET", f"{WES_PREFIX}/runs/{run_id}/status").json()

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        return self._request("POST", f"{WES_PREFIX}/runs/{run_id}/cancel").json()

    def get_run_tasks(self, run_id: str, page_size: int = 10, page_token: Optional[str] = None) -> dict[str, Any]:
        query: dict[str, Any] = {"page_size": page_size}
        if page_token:
            query["page_token"] = page_token
        return self._request("GET", f"{WES_PREFIX}/runs/{run_id}/tasks", params=query).json()

    def get_run_task(self, run_id: str, task_id: str) -> dict[str, Any]:
        return self._request("GET", f"{WES_PREFIX}/runs/{run_id}/tasks/{task_id}").json()

    # -- native Galaxy helpers (staging + logs) ----------------------------

    def job_output(self, job_id: str, which: str = "stdout") -> str:
        """Fetch a job's ``stdout`` or ``stderr`` (plain text)."""
        if which not in ("stdout", "stderr"):
            raise ValueError("which must be 'stdout' or 'stderr'")
        return self._request("GET", f"api/jobs/{job_id}/{which}").text

    def create_history(self, name: str = "WES Demo") -> dict[str, Any]:
        return self._request("POST", "api/histories", json={"name": name}).json()

    def upload_paste(
        self,
        history_id: str,
        content: str,
        *,
        name: str = "wes_input",
        ext: str = "txt",
    ) -> dict[str, Any]:
        """Upload pasted text content as a new dataset, returning the HDA dict.

        ``/api/tools/fetch`` only accepts multipart/form-data, so the fields are
        sent as multipart form parts (via ``files`` with ``(None, value)``).
        """
        targets = [
            {
                "destination": {"type": "hdas"},
                "elements": [{"src": "pasted", "paste_content": content, "ext": ext, "name": name}],
            }
        ]
        multipart = {
            "history_id": (None, history_id),
            "targets": (None, json.dumps(targets)),
        }
        response = self._request("POST", "api/tools/fetch", files=multipart).json()
        return response["outputs"][0]

    def dataset_state(self, history_id: str, hda_id: str) -> str:
        body = self._request("GET", f"api/histories/{history_id}/contents/{hda_id}").json()
        return body.get("state", "unknown")
