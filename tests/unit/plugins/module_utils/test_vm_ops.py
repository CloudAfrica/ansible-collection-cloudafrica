# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import pytest

from ansible_collections.cloudafrica.cloud.plugins.module_utils.vm_ops import (
    ModuleFailure,
    run_vm_action,
    run_vm_info,
    snake_keys,
)

from ...fake_api import TOKEN, ok, problem, vm

VMS = "/v1/vms"
OPERATION = "/v1/operations/op-1"


def listing(*vms):
    return ok({"data": list(vms)})


def accepted(path):
    return ok({"operationId": "op-1"}, 202, {"Location": "/v1/operations/op-1"})


def action_path(action, vm_id="vm-1"):
    return "/v1/vms/%s/actions/%s" % (vm_id, action.replace("_", "-"))


def params(action, **extra):
    base = {"id": None, "name": "web-1", "action": action, "wait": True, "wait_timeout": 600, "shutdown_timeout": None}
    base.update(extra)
    return base


# -- vm_info -----------------------------------------------------------------


def test_snake_keys_handles_nested_fields():
    assert snake_keys({"vpcName": 1, "cpu": {"totalCores": 2}, "x": [{"fooBar": 1}]}) == {
        "vpc_name": 1,
        "cpu": {"total_cores": 2},
        "x": [{"foo_bar": 1}],
    }


def test_snake_keys_keeps_the_tags_map_as_written():
    tags = {"CostCentre": "R&D", "envName": "prod", "a-b": "c"}
    assert snake_keys({"vpcName": 1, "tags": tags}) == {"vpc_name": 1, "tags": tags}


def test_vm_info_returns_all_vms_snake_cased_and_never_changed(api, make_client):
    api.on("GET", VMS, listing(vm("a"), vm("b", name="db-1")))
    result = run_vm_info(make_client())
    assert result["changed"] is False
    assert [v["id"] for v in result["vms"]] == ["a", "b"]
    assert result["vms"][0]["vpc_name"] == "prod net"
    assert result["vms"][0]["memory"] == {"total_mb": 2048}


def test_vm_info_by_name_and_no_match_is_an_empty_list(api, make_client):
    api.on("GET", VMS, listing(vm("a"), vm("b", name="db-1")), listing(vm("a")))
    assert [v["id"] for v in run_vm_info(make_client(), name="db-1")["vms"]] == ["b"]
    assert run_vm_info(make_client(), name="nope")["vms"] == []


def test_vm_info_dedupes_a_vm_seen_on_two_pages(api, make_client):
    api.on("GET", VMS, ok({"data": [vm("a")], "nextCursor": "c"}), ok({"data": [vm("a"), vm("b", name="x")]}))
    assert [v["id"] for v in run_vm_info(make_client())["vms"]] == ["a", "b"]


def test_vm_info_by_id_reads_one_vm(api, make_client):
    api.on("GET", "/v1/vms/vm-9", ok(vm("vm-9")))
    assert run_vm_info(make_client(), vm_id="vm-9")["vms"][0]["id"] == "vm-9"


# -- vm_action: no-ops, check mode, failures before a call -------------------


@pytest.mark.parametrize(
    "action,status",
    [("start", "running"), ("shutdown", "stopped"), ("force_stop", "stopped")],
)
def test_no_op_actions_make_no_write(api, make_client, action, status):
    api.on("GET", VMS, listing(vm(status=status)))
    result = run_vm_action(make_client(), params(action), check_mode=False)
    assert result["changed"] is False
    assert api.seen("POST") == []


def test_reboot_on_a_stopped_vm_fails_before_any_call_even_in_check_mode(api, make_client):
    for check_mode in (False, True):
        api.on("GET", VMS, listing(vm(status="stopped")))
        with pytest.raises(ModuleFailure) as exc:
            run_vm_action(make_client(), params("reboot"), check_mode=check_mode)
        assert str(exc.value) == "web-1 is stopped; use action=start"
    assert api.seen("POST") == []


@pytest.mark.parametrize(
    "action,status",
    [("start", "stopped"), ("shutdown", "running"), ("force_stop", "running"), ("reboot", "running"), ("backup", "running")],
)
def test_check_mode_reports_changed_and_makes_no_write(api, make_client, action, status):
    api.on("GET", VMS, listing(vm(status=status)))
    result = run_vm_action(make_client(), params(action), check_mode=True)
    assert result["changed"] is True
    assert api.seen("POST") == []


def test_check_mode_applies_the_no_op_answer_too(api, make_client):
    api.on("GET", VMS, listing(vm(status="running")))
    assert run_vm_action(make_client(), params("start"), check_mode=True)["changed"] is False


def test_an_ambiguous_name_fails_and_lists_the_ids(api, make_client):
    api.on("GET", VMS, listing(vm("vm-b"), vm("vm-a")))
    with pytest.raises(ModuleFailure) as exc:
        run_vm_action(make_client(), params("start"), check_mode=False)
    assert "vm-a, vm-b" in str(exc.value)
    assert exc.value.result["ids"] == ["vm-a", "vm-b"]
    assert api.seen("POST") == []


def test_an_unknown_name_fails(api, make_client):
    api.on("GET", VMS, listing(vm(name="other")))
    with pytest.raises(ModuleFailure) as exc:
        run_vm_action(make_client(), params("start"), check_mode=False)
    assert "no VM is named web-1" in str(exc.value)


# -- vm_action: sending and waiting -----------------------------------------


def test_start_waits_and_returns_the_reread_vm(api, make_client):
    api.on("GET", VMS, listing(vm(status="stopped")))
    api.on("POST", action_path("start"), accepted("op-1"))
    api.on("GET", OPERATION, ok({"id": "op-1", "state": "running"}), ok({"id": "op-1", "state": "complete"}))
    api.on("GET", "/v1/vms/vm-1", ok(vm(status="running")))
    result = run_vm_action(make_client(), params("start"), check_mode=False)
    assert result["changed"] is True
    assert result["vm"]["status"] == "running"
    assert result["operation"] == {"id": "op-1", "location": "/v1/operations/op-1", "state": "complete"}


def test_wait_false_returns_the_accepted_operation_without_polling(api, make_client):
    api.on("GET", VMS, listing(vm(status="stopped")))
    api.on("POST", action_path("start"), accepted("op-1"))
    result = run_vm_action(make_client(), params("start", wait=False), check_mode=False)
    assert result["changed"] is True
    assert result["operation"]["state"] == "accepted"
    assert api.seen("GET", OPERATION) == []


@pytest.mark.parametrize("state", ["failed", "cancelled"])
def test_a_failed_or_cancelled_operation_fails_with_its_kind_and_message(api, make_client, state):
    api.on("GET", VMS, listing(vm(status="running")))
    api.on("POST", action_path("reboot"), accepted("op-1"))
    api.on("GET", OPERATION, ok({"id": "op-1", "state": state, "error": {"kind": "host-down", "message": "node offline"}}))
    with pytest.raises(ModuleFailure) as exc:
        run_vm_action(make_client(), params("reboot"), check_mode=False)
    assert "host-down" in str(exc.value) and "node offline" in str(exc.value)
    assert exc.value.result["operation"]["id"] == "op-1"
    assert exc.value.result["operation"]["state"] == state


def test_a_timeout_fails_and_returns_the_operation_id(api, make_client):
    api.on("GET", VMS, listing(vm(status="stopped")))
    api.on("POST", action_path("start"), accepted("op-1"))
    api.on("GET", OPERATION, *([ok({"id": "op-1", "state": "running"})] * 40))
    with pytest.raises(ModuleFailure) as exc:
        run_vm_action(make_client(), params("start", wait_timeout=15), check_mode=False)
    assert "op-1" in str(exc.value)
    assert exc.value.result["operation"]["id"] == "op-1"


def test_shutdown_passes_its_timeout(api, make_client):
    api.on("GET", VMS, listing(vm(status="running")))
    api.on("POST", action_path("shutdown"), accepted("op-1"))
    run_vm_action(make_client(), params("shutdown", wait=False, shutdown_timeout=90), check_mode=False)
    assert api.seen("POST", action_path("shutdown"))[0]["query"] == {"timeout": "90"}


@pytest.mark.parametrize("status", ["starting", "stopping", "rebooting", "unknown", "shutting-down"])
def test_a_transitional_or_unknown_state_is_sent_the_action(api, make_client, status):
    api.on("GET", VMS, listing(vm(status=status)))
    api.on("POST", action_path("reboot"), accepted("op-1"))
    result = run_vm_action(make_client(), params("reboot", wait=False), check_mode=False)
    assert result["changed"] is True
    assert len(api.seen("POST")) == 1


def test_a_conflict_with_no_body_names_the_action_and_the_status_read(api, make_client):
    api.on("GET", VMS, listing(vm(status="starting")))
    api.on("POST", action_path("shutdown"), (409, {}, b""))
    with pytest.raises(ModuleFailure) as exc:
        run_vm_action(make_client(), params("shutdown"), check_mode=False)
    assert str(exc.value) == "shutdown of web-1 (status: starting) was refused: HTTP 409"
    assert exc.value.result == {"error_type": "", "status": 409}


@pytest.mark.parametrize("action", ["backup", "reboot"])
def test_a_conflict_passes_the_apis_reason_through(api, make_client, action):
    detail = "A backup of this VM is already running."
    api.on("GET", VMS, listing(vm(status="running")))
    api.on("POST", action_path(action), problem("conflict", 409, detail, title="Conflict"))
    with pytest.raises(ModuleFailure) as exc:
        run_vm_action(make_client(), params(action), check_mode=False)
    assert str(exc.value) == "%s of web-1 (status: running) was refused: HTTP 409 conflict: Conflict: %s" % (action, detail)
    assert exc.value.result == {"error_type": "conflict", "status": 409}


def test_a_backup_throttle_fails_with_the_apis_detail(api, make_client):
    detail = "A backup of this VM was started too recently. Try again in 42 seconds."
    api.on("GET", VMS, listing(vm(status="running")))
    api.on("POST", action_path("backup"), problem("action-throttled", 429, detail))
    from ansible_collections.cloudafrica.cloud.plugins.module_utils.client import CloudAfricaError

    with pytest.raises(CloudAfricaError) as exc:
        run_vm_action(make_client(), params("backup"), check_mode=False)
    assert exc.value.type == "action-throttled"
    assert detail in str(exc.value)
    assert len(api.seen("POST")) == 1


def test_a_not_ready_conflict_is_not_mistaken_for_a_state_conflict(api, make_client):
    not_ready = (409, {"Retry-After": "1"}, {"type": "https://api.cloudafrica.net/problems/resource-not-ready", "status": 409})
    api.on("GET", VMS, listing(vm(status="stopped")))
    api.on("POST", action_path("start"), *([not_ready] * 30))
    from ansible_collections.cloudafrica.cloud.plugins.module_utils.client import CloudAfricaError

    with pytest.raises(CloudAfricaError) as exc:
        run_vm_action(make_client(), params("start"), check_mode=False)
    assert exc.value.type == "resource-not-ready"


def test_the_token_is_in_no_result_or_failure(api, make_client):
    api.on("GET", VMS, listing(vm(status="stopped")))
    api.on("POST", action_path("start"), accepted("op-1"))
    api.on("GET", OPERATION, ok({"id": "op-1", "state": "failed", "error": {"kind": "k", "message": "m"}}))
    with pytest.raises(ModuleFailure) as exc:
        run_vm_action(make_client(), params("start"), check_mode=False)
    assert TOKEN not in str(exc.value) and TOKEN not in repr(exc.value.result)
