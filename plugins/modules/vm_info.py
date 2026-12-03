#!/usr/bin/python
# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

DOCUMENTATION = r"""
module: vm_info
short_description: Read CloudAfrica virtual machines
version_added: 0.1.0
description:
  - Returns one VM by id, the VMs with a given name, or all VMs.
  - Needs the C(read:compute) scope.
options:
  id:
    description: The VM id. A VM that does not exist fails the task.
    type: str
  name:
    description: Return the VMs with exactly this name. No match returns an empty list.
    type: str
extends_documentation_fragment:
  - cloudafrica.cloud.auth
attributes:
  check_mode:
    support: full
    description: The module only reads.
  diff_mode:
    support: none
    description: The module does not report a diff.
author:
  - CloudAfrica (@CloudAfrica)
"""

EXAMPLES = r"""
- name: Every VM
  cloudafrica.cloud.vm_info:
  register: all_vms

- name: One VM by name
  cloudafrica.cloud.vm_info:
    name: web-1
  register: web
"""

RETURN = r"""
vms:
  description:
    - VMs in the API's field names, snake-cased (C(vpc_name), C(public_ip), C(cpu.cores)).
    - The keys of C(tags) keep the spelling you gave them.
  returned: always
  type: list
  elements: dict
  sample:
    - id: vm-123
      name: web-1
      status: running
      public_ip: 203.0.113.10
      tags:
        env: prod
"""

from ansible.module_utils.basic import AnsibleModule

from ansible_collections.cloudafrica.cloud.plugins.module_utils.module_base import (
    AUTH_ARGUMENT_SPEC,
    build_client,
    run_guarded,
)
from ansible_collections.cloudafrica.cloud.plugins.module_utils.vm_ops import run_vm_info


def main():
    spec = dict(AUTH_ARGUMENT_SPEC, id={"type": "str"}, name={"type": "str"})
    module = AnsibleModule(argument_spec=spec, mutually_exclusive=[("id", "name")], supports_check_mode=True)
    client = build_client(module)
    run_guarded(module, client, lambda: run_vm_info(client, module.params["id"], module.params["name"]))


if __name__ == "__main__":
    main()
