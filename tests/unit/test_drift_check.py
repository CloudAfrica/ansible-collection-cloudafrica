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
