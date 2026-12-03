# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
"""VM lookups and actions shared by the inventory plugin and the modules."""

from __future__ import annotations

import re

from ansible_collections.cloudafrica.cloud.plugins.module_utils.client import (
    CloudAfricaError,
    OperationError,
    OperationTimeout,
)

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


class ModuleFailure(Exception):
    """A task failure. ``result`` is merged into the module's failure output."""

    def __init__(self, msg, **result):
        super().__init__(msg)
        self.msg = msg
        self.result = result


def snake_case(name):
    return _CAMEL.sub("_", name).lower()


def snake_keys(value):
    """Snake-case every dict key, recursively. API field names such as ``vpcName`` become ``vpc_name``.

    The keys of ``tags`` are the customer's own labels, so that map is kept as it is.
    """
    if isinstance(value, dict):
        return {
            snake_case(str(k)): v if k == "tags" and isinstance(v, dict) else snake_keys(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [snake_keys(v) for v in value]
    return value


def dedupe_by_id(vms):
    """The VM list is offset-paged under the cursor, so a VM can be seen twice. Keep the first sighting."""
    seen = set()
    unique = []
    for vm in vms:
        vm_id = vm.get("id")
        if vm_id in seen:
            continue
        seen.add(vm_id)
        unique.append(vm)
    return unique


def list_vms(client):
    return dedupe_by_id(client.list_vms())


def vm_label(vm):
    return vm.get("name") or vm.get("id")


def find_vms(client, vm_id=None, name=None):
    if vm_id:
        return [client.get_vm(vm_id)]
    vms = list_vms(client)
    if name:
        vms = [vm for vm in vms if vm.get("name") == name]
    return vms


def run_vm_info(client, vm_id=None, name=None):
    return {"changed": False, "vms": [snake_keys(vm) for vm in find_vms(client, vm_id, name)]}


def resolve_one(client, vm_id=None, name=None):
    if vm_id:
        return client.get_vm(vm_id)
    matches = find_vms(client, name=name)
    if not matches:
        raise ModuleFailure("no VM is named %s" % name)
    if len(matches) > 1:
        ids = ", ".join(sorted(str(vm.get("id")) for vm in matches))
        raise ModuleFailure("%d VMs are named %s; use id instead. ids: %s" % (len(matches), name, ids), ids=sorted(str(vm.get("id")) for vm in matches))
    return matches[0]


def run_vm_action(client, params, check_mode):
    action = params["action"]
    vm = resolve_one(client, params.get("id"), params.get("name"))
    label = vm_label(vm)
    status = str(vm.get("status") or "").lower()

    if (action == "start" and status == "running") or (action in ("shutdown", "force_stop") and status == "stopped"):
        return {"changed": False, "vm": snake_keys(vm), "msg": "%s is already %s" % (label, status)}
    if action == "reboot" and status == "stopped":
        raise ModuleFailure("%s is stopped; use action=start" % label)
    if check_mode:
        return {"changed": True, "vm": snake_keys(vm), "msg": "would %s %s" % (action.replace("_", " "), label)}

    try:
        accepted = client.vm_action(vm["id"], action, params.get("shutdown_timeout"))
    except CloudAfricaError as exc:
        if exc.status == 409 and exc.type not in ("resource-not-ready", "idempotency-in-progress"):
            message = "%s of %s (status: %s) was refused: %s" % (action, label, status or "unknown", exc)
            raise ModuleFailure(message, error_type=exc.type, status=exc.status) from exc
        raise

    operation_id = accepted.get("operationId")
    location = accepted.get("location") or ("/v1/operations/%s" % operation_id if operation_id else None)
    if not location:
        raise ModuleFailure("the API accepted %s of %s but returned no operation to follow" % (action, label))
    operation = {"id": operation_id, "location": location, "state": "accepted"}
    if not params.get("wait", True):
        return {"changed": True, "vm": snake_keys(vm), "operation": operation}

    try:
        final = client.wait_for_operation(location, params.get("wait_timeout", 600))
    except OperationError as exc:
        raise ModuleFailure(
            "%s of %s did not finish: operation %s %s: %s"
            % (action, label, exc.operation_id, exc.state, ": ".join(p for p in (exc.kind, exc.message) if p) or "no detail"),
            operation={"id": operation_id, "location": location, "state": exc.state, "error_kind": exc.kind, "error_message": exc.message},
        ) from exc
    except OperationTimeout as exc:
        raise ModuleFailure(
            "%s of %s was still running after %s seconds; operation id %s" % (action, label, exc.seconds, operation_id),
            operation=operation,
        ) from exc
    operation["state"] = str(final.get("state") or "complete").lower()
    return {"changed": True, "vm": snake_keys(client.get_vm(vm["id"])), "operation": operation}
