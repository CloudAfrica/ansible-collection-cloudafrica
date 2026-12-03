# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

DOCUMENTATION = r"""
name: inventory
short_description: CloudAfrica virtual machines as inventory
version_added: 0.1.0
description:
  - Builds hosts and groups from the VMs the token can see, using C(GET /v1/vms). Needs the C(read:compute) scope
    and, on a service-account token, at least the C(Viewer) level.
  - The API pages the list by cursor, so a VM created or deleted while the plugin reads it can be seen twice or
    skipped. The plugin keeps the first sighting of each id. A skipped VM appears on the next run.
  - Host names come from O(hostname). If several VMs share a name, the one created first keeps it and each later one
    is named C(<name>_<id>), with a warning. A VM with no usable address is skipped, shown at C(-vvv).
  - Host variables are the VM fields, snake-cased and prefixed C(cloudafrica_), for example C(cloudafrica_vpc_name).
  - Default groups are C(cloudafrica), C(cloudafrica_dc_<datacenter>), C(cloudafrica_vpc_<vpc name>) and
    C(cloudafrica_status_<status>). A VM with tags is also in C(cloudafrica_tag_<key>) for each tag, and in
    C(cloudafrica_tag_<key>_<value>) for each tag that has a value. Group names are made safe for Ansible, so
    C(cost-centre) becomes C(cost_centre).
    Two different tags can give the same group name, for example C(cost-centre) and C(cost.centre), or the key
    C(env_prod) and C(env=prod). Their VMs then share the group, and the plugin shows a warning.
  - The tags are the host variable C(cloudafrica_tags), a map from key to value. The keys keep the spelling you gave them.
options:
  plugin:
    description: The name of this plugin. Use the full name.
    required: true
    type: str
    choices: ['cloudafrica.cloud.inventory']
  token:
    description:
      - A CloudAfrica service-account token (C(cak_...)). Prefer the environment variable to a value in the file.
    type: str
    env:
      - name: CLOUDAFRICA_TOKEN
  endpoint:
    description:
      - Base URL of the CloudAfrica public API, without C(/v1).
      - An C(http) endpoint is accepted only for C(localhost) or a loopback address.
    type: str
    default: https://api.cloudafrica.net
    env:
      - name: CLOUDAFRICA_ENDPOINT
  hostname:
    description: The VM field to use as the host name.
    type: str
    default: name
    choices: [name, slug, id]
  ansible_host_preference:
    description: Address fields to try, in order, for C(ansible_host). The first one with a value wins.
    type: list
    elements: str
    default: [public_ip, private_ip]
  status:
    description: Keep only VMs in these states, for example C(running). Empty keeps all.
    type: list
    elements: str
    default: []
  tags:
    description:
      - Keep only VMs that carry all of these tags. Each entry is a tag key, such as C(env), or C(key=value), such as
        C(env=prod). The API applies the filter. Empty keeps all.
    type: list
    elements: str
    default: []
extends_documentation_fragment:
  - constructed
  - inventory_cache
"""

EXAMPLES = r"""
# cloudafrica.yml
plugin: cloudafrica.cloud.inventory
status: [running]
tags: [env=prod]
keyed_groups:
  - key: cloudafrica_image
    prefix: image
"""

import hashlib

from ansible.errors import AnsibleError
from ansible.inventory.group import to_safe_group_name
from ansible.plugins.inventory import BaseInventoryPlugin, Cacheable, Constructable

from ansible_collections.cloudafrica.cloud.plugins.module_utils.client import (
    CloudAfricaClient,
    CloudAfricaError,
)
from ansible_collections.cloudafrica.cloud.plugins.module_utils.vm_ops import dedupe_by_id, snake_keys

ADDRESS_FIELDS = {"public_ip": "publicIp", "private_ip": "privateIp"}


class InventoryModule(BaseInventoryPlugin, Constructable, Cacheable):
    NAME = "cloudafrica.cloud.inventory"

    def verify_file(self, path):
        return super().verify_file(path) and path.endswith(("cloudafrica.yml", "cloudafrica.yaml"))

    def parse(self, inventory, loader, path, cache=True):
        super().parse(inventory, loader, path, cache)
        self._read_config_data(path)

        use_cache = self.get_option("cache") and cache
        update_cache = self.get_option("cache") and not cache
        filters = self._tag_filters()
        key = self.get_cache_key(path)
        if filters:
            key += "_" + hashlib.sha256("\n".join(sorted(filters)).encode("utf-8")).hexdigest()[:12]
        vms = None
        if use_cache:
            try:
                vms = self._cache[key]
            except KeyError:
                update_cache = True
        if vms is None:
            vms = self._fetch(filters)
        if update_cache:
            self._cache[key] = vms

        self._populate(vms)

    def _fetch(self, filters):
        token = self.get_option("token")
        if not token:
            raise AnsibleError("a token is required: set the token option or CLOUDAFRICA_TOKEN")
        try:
            client = CloudAfricaClient(token, endpoint=self.get_option("endpoint"))
            return client.list_vms(tags=filters)
        except ValueError as exc:
            raise AnsibleError(str(exc)) from None
        except CloudAfricaError as exc:
            raise AnsibleError("could not list VMs: %s" % exc) from None

    def _tag_filters(self):
        filters = []
        for entry in self.get_option("tags") or []:
            text = str(entry).strip()
            if not text:
                raise AnsibleError("tags: an entry is empty; use a tag key such as env, or key=value such as env=prod")
            filters.append(text)
        return filters

    def _populate(self, vms):
        self._tag_origins = {}
        field = self.get_option("hostname")
        names = self._assign_names(dedupe_by_id(vms), field)
        wanted = {str(s).lower() for s in self.get_option("status")}
        strict = self.get_option("strict")

        for vm, name in names:
            if wanted and str(vm.get("status") or "").lower() not in wanted:
                continue
            address = self._address(vm)
            if address is None:
                self.display.vvv("cloudafrica: skipping %s (%s): it has no address yet" % (name, vm.get("id")))
                continue

            self.inventory.add_host(name)
            variables = {"ansible_host": address}
            for key, value in snake_keys(vm).items():
                variables["cloudafrica_" + key] = value
            for key, value in variables.items():
                self.inventory.set_variable(name, key, value)

            self._add_default_groups(name, vm)
            self._set_composite_vars(self.get_option("compose"), variables, name, strict)
            self._add_host_to_composed_groups(self.get_option("groups"), variables, name, strict)
            self._add_host_to_keyed_groups(self.get_option("keyed_groups"), variables, name, strict)
        self._warn_on_tag_group_clashes()

    def _assign_names(self, vms, field):
        """Name each VM. The earliest createdAt keeps a shared name, so an existing host keeps its name."""
        wanted = [(vm, str(vm.get(field) or vm.get("id"))) for vm in vms]
        by_name = {}
        for vm, name in wanted:
            by_name.setdefault(name, []).append(vm)
        renamed = {}
        for name, group in by_name.items():
            if len(group) < 2:
                continue
            group.sort(key=lambda v: (str(v.get("createdAt") or ""), str(v.get("id"))))
            for later in group[1:]:
                renamed[later["id"]] = "%s_%s" % (name, later["id"])
        if renamed:
            self.display.warning(
                "cloudafrica: several VMs share a host name; the oldest keeps it and these were renamed: %s"
                % ", ".join(sorted(renamed.values()))
            )
        return [(vm, renamed.get(vm.get("id"), name)) for vm, name in wanted]

    def _address(self, vm):
        for preference in self.get_option("ansible_host_preference"):
            value = vm.get(ADDRESS_FIELDS.get(preference, preference))
            if value:
                return str(value)
        return None

    def _tag_group(self, name, tag):
        """Note which tag a group name came from, so that two tags sharing one safe name can be reported."""
        safe = to_safe_group_name(name, force=True, silent=True)
        self._tag_origins.setdefault(safe, set()).add(tag)
        return name

    def _warn_on_tag_group_clashes(self):
        clashes = [
            "%s (%s)" % (group, ", ".join(sorted(tags)))
            for group, tags in sorted(self._tag_origins.items())
            if len(tags) > 1
        ]
        if clashes:
            self.display.warning(
                "cloudafrica: different tags give the same group name, so their VMs share the group: %s"
                % "; ".join(clashes)
            )

    def _add_default_groups(self, host, vm):
        groups = ["cloudafrica"]
        for prefix, field in (("dc", "datacenter"), ("vpc", "vpcName"), ("status", "status")):
            value = vm.get(field)
            if value:
                groups.append("cloudafrica_%s_%s" % (prefix, str(value).lower() if prefix == "status" else value))
        for key, value in sorted((vm.get("tags") or {}).items()):
            groups.append(self._tag_group("cloudafrica_tag_%s" % key, str(key)))
            if value not in (None, ""):
                groups.append(self._tag_group("cloudafrica_tag_%s_%s" % (key, value), "%s=%s" % (key, value)))
        for group in groups:
            actual = self.inventory.add_group(to_safe_group_name(group, force=True, silent=True))
            self.inventory.add_child(actual, host)
