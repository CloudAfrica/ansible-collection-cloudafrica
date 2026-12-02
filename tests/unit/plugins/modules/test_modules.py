# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import json

import pytest
from ansible.module_utils.testing import patch_module_args

from ansible_collections.cloudafrica.cloud.plugins.modules import vm_action, vm_info

from ...fake_api import TOKEN, ok, problem, vm


class Exited(Exception):
    def __init__(self, result, failed):
        self.result = result
        self.failed = failed


@pytest.fixture
def run(monkeypatch):
    monkeypatch.delenv("CLOUDAFRICA_TOKEN", raising=False)
    monkeypatch.delenv("CLOUDAFRICA_ENDPOINT", raising=False)

    def call(module, args, check_mode=False):
        from ansible.module_utils import basic

        def exit_json(self, **kw):
            raise Exited(kw, False)

        def fail_json(self, msg, **kw):
            raise Exited(dict(kw, msg=msg), True)

        monkeypatch.setattr(basic.AnsibleModule, "exit_json", exit_json)
        monkeypatch.setattr(basic.AnsibleModule, "fail_json", fail_json)
        with patch_module_args(dict(args, _ansible_check_mode=check_mode)):
            try:
                module.main()
            except Exited as done:
                return done
        raise AssertionError("module did not exit")

    return call


def test_vm_info_end_to_end(run, api):
    api.on("GET", "/v1/vms", ok({"data": [vm("a", name="web-1")]}))
    done = run(vm_info, {"token": TOKEN, "endpoint": api.endpoint, "name": "web-1"})
    assert not done.failed and done.result["changed"] is False
    assert done.result["vms"][0]["id"] == "a"


def test_vm_info_is_the_same_in_check_mode(run, api):
    api.on("GET", "/v1/vms", ok({"data": []}))
    done = run(vm_info, {"token": TOKEN, "endpoint": api.endpoint}, check_mode=True)
    assert not done.failed and done.result["vms"] == []


def test_vm_action_check_mode_end_to_end_makes_no_write(run, api):
    api.on("GET", "/v1/vms", ok({"data": [vm("a", status="stopped")]}))
    done = run(vm_action, {"token": TOKEN, "endpoint": api.endpoint, "name": "web-1", "action": "start"}, check_mode=True)
    assert not done.failed and done.result["changed"] is True
    assert api.seen("POST") == []


def test_vm_action_failure_is_a_task_failure(run, api):
    api.on("GET", "/v1/vms", ok({"data": [vm("a", status="stopped")]}))
    done = run(vm_action, {"token": TOKEN, "endpoint": api.endpoint, "id": "a", "action": "reboot"})
    assert done.failed is True


def test_an_api_error_fails_with_its_type_and_status(run, api):
    api.on("GET", "/v1/vms/zzz", problem("not-found", 404, "no such VM"))
    done = run(vm_info, {"token": TOKEN, "endpoint": api.endpoint, "id": "zzz"})
    assert done.failed and done.result["status"] == 404 and done.result["error_type"] == "not-found"
    assert TOKEN not in json.dumps(done.result)


def test_a_missing_token_fails_without_a_request(run, api):
    done = run(vm_info, {"endpoint": api.endpoint})
    assert done.failed and "token is required" in done.result["msg"]
    assert api.requests == []


def test_the_token_can_come_from_the_environment(run, api, monkeypatch):
    monkeypatch.setenv("CLOUDAFRICA_TOKEN", TOKEN)
    api.on("GET", "/v1/vms", ok({"data": []}))
    done = run(vm_info, {"endpoint": api.endpoint})
    assert not done.failed
    assert api.requests[0]["headers"]["authorization"] == "Bearer " + TOKEN


def test_a_bad_endpoint_fails_the_task(run):
    done = run(vm_info, {"token": TOKEN, "endpoint": "http://api.example.com"})
    assert done.failed and "https" in done.result["msg"] and TOKEN not in done.result["msg"]


def test_vm_action_needs_exactly_one_of_id_and_name(run, api):
    both = run(vm_action, {"token": TOKEN, "endpoint": api.endpoint, "id": "a", "name": "b", "action": "start"})
    neither = run(vm_action, {"token": TOKEN, "endpoint": api.endpoint, "action": "start"})
    assert both.failed and neither.failed
    assert api.requests == []
