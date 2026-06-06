"""Unit tests for the WES client and CLI parser, using mocked HTTP."""

import json

import pytest
import responses

from gxy_wes import (
    detect_workflow_type,
    WesClient,
    WesError,
)
from gxy_wes.cli import (
    _parser,
    example_workflow_text,
)

BASE = "http://galaxy.example"


def test_detect_workflow_type_format2():
    assert detect_workflow_type("class: GalaxyWorkflow\nsteps: {}\n") == "gx_workflow_format2"


def test_detect_workflow_type_native_json():
    assert detect_workflow_type('{"steps": {}, "a_galaxy_workflow": "true"}') == "gx_workflow_ga"


def test_detect_workflow_type_format2_json():
    assert detect_workflow_type('{"class": "GalaxyWorkflow"}') == "gx_workflow_format2"


def test_example_workflow_bundled():
    assert "class: GalaxyWorkflow" in example_workflow_text()


def test_parser_builds_and_requires_command():
    parser = _parser()
    with pytest.raises(SystemExit):
        parser.parse_args([])
    # Connection options must work *after* the subcommand (natural CLI usage).
    args = parser.parse_args(["status", "abc123", "--galaxy-url", BASE, "--api-key", "k"])
    assert args.command == "status"
    assert args.run_id == "abc123"
    assert args.galaxy_url == BASE
    assert args.api_key == "k"


@responses.activate
def test_service_info_is_unauthenticated():
    responses.add(
        responses.GET,
        f"{BASE}/ga4gh/wes/v1/service-info",
        json={"name": "Galaxy WES API"},
        status=200,
    )
    client = WesClient(BASE, api_key="secret")
    assert client.service_info()["name"] == "Galaxy WES API"
    assert "x-api-key" not in responses.calls[0].request.headers


@responses.activate
def test_submit_run_sends_multipart_and_params():
    responses.add(
        responses.POST,
        f"{BASE}/ga4gh/wes/v1/runs",
        json={"run_id": "r1"},
        status=200,
    )
    client = WesClient(BASE, api_key="secret")
    result = client.submit_run(
        workflow_type="gx_workflow_format2",
        workflow_url="gxworkflow://abc",
        params={"input1": {"src": "hda", "id": "x"}},
        engine_parameters={"history_id": "h1"},
    )
    assert result["run_id"] == "r1"
    request = responses.calls[0].request
    assert request.headers["x-api-key"] == "secret"
    body = request.body.decode() if isinstance(request.body, bytes) else request.body
    assert "gx_workflow_format2" in body
    # workflow_url is form-encoded (gxworkflow%3A%2F%2Fabc); check the scheme survives.
    assert "gxworkflow" in body


@responses.activate
def test_error_body_surfaces_err_msg():
    responses.add(
        responses.GET,
        f"{BASE}/ga4gh/wes/v1/runs/missing",
        json={"err_msg": "Invocation missing not found", "err_code": 0},
        status=404,
    )
    client = WesClient(BASE, api_key="secret")
    with pytest.raises(WesError) as excinfo:
        client.get_run("missing")
    assert excinfo.value.status_code == 404
    assert "Invocation missing not found" in str(excinfo.value)


@responses.activate
def test_job_output_plain_text():
    responses.add(responses.GET, f"{BASE}/api/jobs/j1/stderr", body="boom\n", status=200)
    client = WesClient(BASE, api_key="secret")
    assert client.job_output("j1", which="stderr") == "boom\n"


def test_upload_paste_builds_targets(monkeypatch):
    captured = {}

    class FakeResponse:
        ok = True

        def json(self):
            return {"outputs": [{"id": "hda1"}]}

    def fake_request(method, path, **kwargs):  # noqa: ANN001
        captured["files"] = kwargs.get("files")
        return FakeResponse()

    client = WesClient(BASE, api_key="secret")
    monkeypatch.setattr(client, "_request", fake_request)
    hda = client.upload_paste("h1", "content", name="thing", ext="txt")
    assert hda["id"] == "hda1"
    # fetch requires multipart; fields are (None, value) tuples.
    targets = json.loads(captured["files"]["targets"][1])
    assert targets[0]["elements"][0]["paste_content"] == "content"
