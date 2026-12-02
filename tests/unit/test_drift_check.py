# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[2] / "tools" / "drift_check.py"
pytestmark = pytest.mark.skipif(not TOOL.is_file(), reason="tools/ is not part of a built collection")

SPEC = {
    "paths": {"/v1/vms": {"get": {"parameters": [{"name": "limit", "in": "query"}]}}},
    "components": {"schemas": {"Vm": {"properties": {"id": {}, "name": {}}}}},
}


def load():
    spec = importlib.util.spec_from_file_location("drift_check", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(tmp_path, table, spec=None, source="gateway OpenAPI, test"):
    spec = SPEC if spec is None else spec
    client = tmp_path / "client.py"
    client.write_text("API_USES = %r\n" % (table,))
    (tmp_path / "openapi.json").write_text(json.dumps(spec))
    (tmp_path / "openapi.source").write_text(source)
    return load().main(
        ["--client", str(client), "--spec", str(tmp_path / "openapi.json"), "--source", str(tmp_path / "openapi.source")]
    )


GOOD = {"x": {"method": "GET", "path": "/v1/vms", "query": ["limit"], "reads": {"Vm": ["id"]}}}


def test_a_matching_table_passes(tmp_path):
    assert run(tmp_path, GOOD) == 0


@pytest.mark.parametrize(
    "mutate",
    [
        lambda e: e.update(path="/v1/gone"),
        lambda e: e.update(method="POST"),
        lambda e: e.update(query=["cursor"]),
        lambda e: e.update(reads={"Vm": ["missing"]}),
        lambda e: e.update(reads={"Nope": ["id"]}),
    ],
)
def test_each_kind_of_drift_fails(tmp_path, mutate):
    entry = json.loads(json.dumps(GOOD["x"]))
    mutate(entry)
    assert run(tmp_path, {"x": entry}) == 1


def test_a_missing_source_record_fails(tmp_path):
    assert run(tmp_path, GOOD, source="  \n") == 1


def body_spec(request_body, required=()):
    return {
        "paths": {"/v1/go": {"post": {} if request_body is None else {"requestBody": request_body}}},
        "components": {"schemas": {"Go": {"properties": {"mode": {}, "notes": {}}, "required": list(required)}}},
    }


JSON_BODY = {"required": True, "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Go"}}}}
OPTIONAL_BODY = dict(JSON_BODY, required=False)


def inline(schema):
    return {"required": True, "content": {"application/json": {"schema": schema}}}


GONE = {"$ref": "#/components/schemas/Gone"}
ALLOF_GO = inline({"allOf": [{"$ref": "#/components/schemas/Go"}]})


def go(**extra):
    return {"go": dict({"method": "POST", "path": "/v1/go"}, **extra)}


@pytest.mark.parametrize(
    "request_body, required, table",
    [
        (JSON_BODY, (), go(body=[])),
        (JSON_BODY, ("mode",), go(body=["mode"])),
        (ALLOF_GO, ("mode",), go(body=["mode"])),
        (OPTIONAL_BODY, (), go()),
        (None, (), go()),
    ],
    ids=["required body sent", "required field sent", "required field sent through allOf", "optional body not sent", "no body either side"],
)
def test_a_matching_request_body_passes(tmp_path, request_body, required, table):
    assert run(tmp_path, table, body_spec(request_body, required)) == 0


@pytest.mark.parametrize(
    "request_body, required, table, message",
    [
        (JSON_BODY, (), go(), "requires a request body"),
        (None, (), go(body=[]), "takes no JSON request body"),
        ({"required": True, "content": {"text/plain": {}}}, (), go(body=[]), "takes no JSON request body"),
        (JSON_BODY, ("mode",), go(body=[]), "requires body field mode"),
        (ALLOF_GO, ("mode",), go(body=[]), "requires body field mode"),
        (JSON_BODY, (), go(body=["gone"]), "body field gone is not in the request schema"),
        ({"$ref": "#/components/requestBodies/Go"}, (), go(), "cannot read"),
        (inline(GONE), (), go(body=[]), "Gone is not in the spec"),
        (inline({"allOf": [GONE]}), (), go(body=[]), "Gone is not in the spec"),
        (inline({"oneOf": [{"required": ["mode"]}]}), (), go(body=[]), "oneOf is not followed"),
        (inline({"anyOf": [{"required": ["mode"]}]}), (), go(body=[]), "anyOf is not followed"),
    ],
    ids=[
        "body not sent", "body not taken", "not json", "required field not sent",
        "required field through allOf not sent", "unknown field", "ref body",
        "missing schema", "missing schema in allOf", "oneOf", "anyOf",
    ],
)
def test_request_body_drift_fails(tmp_path, capsys, request_body, required, table, message):
    assert run(tmp_path, table, body_spec(request_body, required)) == 1
    assert message in capsys.readouterr().err
