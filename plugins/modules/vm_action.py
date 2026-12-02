#!/usr/bin/python
# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

DOCUMENTATION = r"""
module: vm_action
short_description: Start, stop or reboot a CloudAfrica VM, or start a backup
version_added: 0.1.0
description:
  - Runs one action on one VM and, by default, waits for the operation to finish.
  - C(start), C(shutdown), C(force_stop) and C(reboot) need the C(write:compute) scope. C(backup) needs C(write:backup).
    Every action also needs C(read:compute), to read the VM first.
  - C(start) on a running VM, and C(shutdown) or C(force_stop) on a stopped VM, change nothing.
  - C(reboot) on a stopped VM fails, also in check mode. Use C(start).
  - C(backup) is refused while the account's minimum interval between ad-hoc backups has not passed. The task fails
    with the API's message, which gives the wait in seconds. Running a play that backs up a VM again inside that window
    therefore fails.
options:
  id:
    description: The VM id. Exactly one of O(id) and O(name) is required.
    type: str
  name:
    description: The VM name. A name that matches more than one VM fails and lists their ids.
    type: str
  action:
    description: What to do.
    type: str
    required: true
    choices: [start, shutdown, force_stop, reboot, backup]
  wait:
    description: Wait for the operation to finish.
    type: bool
    default: true
  wait_timeout:
    description: Seconds to wait when O(wait=true). A timeout fails the task and returns the operation id.
    type: int
    default: 600
  shutdown_timeout:
    description: Seconds the API waits for the guest to shut down, for O(action=shutdown).
    type: int
extends_documentation_fragment:
  - cloudafrica.cloud.auth
attributes:
  check_mode:
    support: full
    description: Reports the C(changed) value it would return and makes no change.
  diff_mode:
    support: none
    description: The module does not report a diff.
author:
  - CloudAfrica (@CloudAfrica)
"""

EXAMPLES = r"""
- name: Make sure web-1 is running
  cloudafrica.cloud.vm_action:
    name: web-1
    action: start

- name: Reboot without waiting
  cloudafrica.cloud.vm_action:
    id: vm-123
    action: reboot
    wait: false
"""

RETURN = r"""
vm:
  description: The VM after the action, re-read when O(wait=true).
  returned: when the VM was found
  type: dict
operation:
  description: The operation the API started.
  returned: when an action was sent
  type: dict
  contains:
    id:
      description: The operation id.
      type: str
    location:
      description: The path to poll.
      type: str
    state:
      description: C(accepted) when not waiting, otherwise the final state.
      type: str
"""

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.cloudafrica.cloud.plugins.module_utils.module_base import (
    AUTH_ARGUMENT_SPEC,
    build_client,
    run_guarded,
)
from ansible_collections.cloudafrica.cloud.plugins.module_utils.vm_ops import run_vm_action


def main():
    spec = dict(
        AUTH_ARGUMENT_SPEC,
        id={"type": "str"},
        name={"type": "str"},
        action={"type": "str", "required": True, "choices": ["start", "shutdown", "force_stop", "reboot", "backup"]},
        wait={"type": "bool", "default": True},
        wait_timeout={"type": "int", "default": 600},
        shutdown_timeout={"type": "int"},
    )
    module = AnsibleModule(
        argument_spec=spec,
        mutually_exclusive=[("id", "name")],
        required_one_of=[("id", "name")],
        supports_check_mode=True,
    )
    client = build_client(module)
    run_guarded(module, client, lambda: run_vm_action(client, module.params, module.check_mode))


if __name__ == "__main__":
    main()
