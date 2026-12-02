# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
"""Argument spec and error handling shared by the modules."""

from __future__ import annotations

from ansible.module_utils.basic import env_fallback

from ansible_collections.cloudafrica.cloud.plugins.module_utils.client import (
    DEFAULT_ENDPOINT,
    CloudAfricaClient,
    CloudAfricaError,
)
from ansible_collections.cloudafrica.cloud.plugins.module_utils.vm_ops import ModuleFailure

AUTH_ARGUMENT_SPEC = {
    "token": {"type": "str", "no_log": True, "fallback": (env_fallback, ["CLOUDAFRICA_TOKEN"])},
    "endpoint": {"type": "str", "default": DEFAULT_ENDPOINT, "fallback": (env_fallback, ["CLOUDAFRICA_ENDPOINT"])},
}


def build_client(module):
    token = module.params.get("token")
    if not token:
        module.fail_json(msg="a token is required: set the token option or CLOUDAFRICA_TOKEN")
    try:
        return CloudAfricaClient(token, endpoint=module.params["endpoint"])
    except ValueError as exc:
        module.fail_json(msg=str(exc))


def run_guarded(module, client, work):
    """Run ``work`` and turn the collection's errors into a task failure."""
    try:
        module.exit_json(**work())
    except ModuleFailure as exc:
        module.fail_json(msg=exc.msg, **exc.result)
    except CloudAfricaError as exc:
        module.fail_json(msg=str(exc), error_type=exc.type, status=exc.status)
