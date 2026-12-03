# Copyright (c) CloudAfrica
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

import pytest
from ansible.errors import AnsibleError
from ansible.inventory.data import InventoryData
from ansible.parsing.dataloader import DataLoader
from ansible.plugins.loader import inventory_loader

from ...fake_api import TOKEN, ok, problem, vm


@pytest.fixture
def plugin(monkeypatch):
    monkeypatch.delenv("CLOUDAFRICA_TOKEN", raising=False)
    monkeypatch.delenv("CLOUDAFRICA_ENDPOINT", raising=False)
    inv = inventory_loader.get("cloudafrica.cloud.inventory")
    assert inv is not None, "the collection is not on the collections path"
    inv.inventory = InventoryData()
    warnings = []
    inv.display = type(
        "D",
        (),
        {
            "warning": lambda self, msg, *a, **k: warnings.append(msg),
            "vvv": lambda self, msg, *a, **k: warnings.append("vvv:" + msg),
        },
    )()
    inv.warnings = warnings
    return inv


def write_config(tmp_path, body):
    path = tmp_path / "prod.cloudafrica.yml"
    path.write_text("plugin: cloudafrica.cloud.inventory\n" + body)
    return str(path)


def populate(plugin, vms, **options):
    base = {"plugin": "cloudafrica.cloud.inventory", "token": TOKEN}
    base.update(options)
    plugin.set_options(direct=base)
    plugin._populate(vms)
    return plugin.inventory


def hostvars(inventory, name):
    return inventory.get_host(name).get_vars()


def test_hosts_get_prefixed_snake_cased_vars_and_an_address(plugin):
    inv = populate(plugin, [vm("a", publicIp="203.0.113.5", privateIp="10.0.0.5")])
    host = hostvars(inv, "web-1")
    assert host["ansible_host"] == "203.0.113.5"
    assert host["cloudafrica_vpc_name"] == "prod net"
    assert host["cloudafrica_id"] == "a"
    assert host["cloudafrica_cpu"] == {"cores": 2}
    assert host["cloudafrica_memory"] == {"total_mb": 2048}


def test_default_groups(plugin):
    inv = populate(plugin, [vm("a", publicIp="203.0.113.5", status="Running")])
    groups = sorted(g for g in inv.groups if g not in ("all", "ungrouped"))
    assert groups == ["cloudafrica", "cloudafrica_dc_jnb1", "cloudafrica_status_running", "cloudafrica_vpc_prod_net"]
    assert "web-1" in inv.groups["cloudafrica"].get_hosts().__repr__() or any(
        h.name == "web-1" for h in inv.groups["cloudafrica"].get_hosts()
    )


def test_a_vm_without_an_address_is_skipped_quietly(plugin):
    inv = populate(plugin, [vm("a", publicIp=None, privateIp=None), vm("b", name="db", publicIp="1.2.3.4")])
    assert "web-1" not in inv.hosts and "db" in inv.hosts
    assert any(m.startswith("vvv:") and "web-1" in m for m in plugin.warnings)
    assert not [m for m in plugin.warnings if not m.startswith("vvv:")]


def test_the_default_preference_is_public_then_private(plugin):
    inv = populate(plugin, [vm("a", publicIp=None, privateIp="10.9.9.9"), vm("b", name="db", publicIp="5.5.5.5", privateIp="10.1.1.1")])
    assert hostvars(inv, "web-1")["ansible_host"] == "10.9.9.9"
    assert hostvars(inv, "db")["ansible_host"] == "5.5.5.5"


def test_preference_can_put_private_first(plugin):
    inv = populate(plugin, [vm("b", publicIp="5.5.5.5", privateIp="10.1.1.1")], ansible_host_preference=["private_ip", "public_ip"])
    assert hostvars(inv, "web-1")["ansible_host"] == "10.1.1.1"


@pytest.mark.parametrize("field,expected", [("name", "My VM"), ("slug", "my-vm"), ("id", "vm-7")])
def test_hostname_choices(plugin, field, expected):
    inv = populate(plugin, [vm("vm-7", name="My VM", publicIp="1.1.1.1")], hostname=field)
    assert list(inv.hosts) == [expected]


def test_duplicate_names_keep_the_oldest_plain_and_rename_later_ones_with_a_warning(plugin):
    vms = [
        vm("vm-new", name="web", publicIp="1.1.1.2", createdAt="2026-03-01T00:00:00Z"),
        vm("vm-old", name="web", publicIp="1.1.1.1", createdAt="2026-01-01T00:00:00Z"),
        vm("vm-mid", name="web", publicIp="1.1.1.3", createdAt="2026-02-01T00:00:00Z"),
    ]
    inv = populate(plugin, vms)
    assert sorted(inv.hosts) == ["web", "web_vm-mid", "web_vm-new"]
    assert hostvars(inv, "web")["cloudafrica_id"] == "vm-old"
    warned = [m for m in plugin.warnings if not m.startswith("vvv:")]
    assert len(warned) == 1 and "web_vm-mid" in warned[0] and "web_vm-new" in warned[0]


def test_slug_collisions_are_deduped_the_same_way(plugin):
    vms = [
        vm("a", name="web 1", publicIp="1.1.1.1", createdAt="2026-01-01T00:00:00Z"),
        vm("b", name="web-1", publicIp="1.1.1.2", createdAt="2026-02-01T00:00:00Z"),
    ]
    inv = populate(plugin, vms, hostname="slug")
    assert sorted(inv.hosts) == ["web-1", "web-1_b"]


def test_a_vm_seen_on_two_pages_is_one_host(plugin):
    inv = populate(plugin, [vm("a", publicIp="1.1.1.1"), vm("a", publicIp="1.1.1.1")])
    assert list(inv.hosts) == ["web-1"]
    assert not [m for m in plugin.warnings if not m.startswith("vvv:")]


def test_the_status_filter_drops_vms_without_renaming_the_others(plugin):
    vms = [
        vm("old", name="web", status="stopped", publicIp="1.1.1.1", createdAt="2026-01-01T00:00:00Z"),
        vm("new", name="web", status="running", publicIp="1.1.1.2", createdAt="2026-02-01T00:00:00Z"),
    ]
    inv = populate(plugin, vms, status=["running"])
    assert list(inv.hosts) == ["web_new"]


def test_keyed_groups_compose_and_groups_work(plugin, tmp_path):
    path = write_config(
        tmp_path,
        "token: %s\n"
        "strict: true\n"
        "keyed_groups:\n  - key: cloudafrica_image\n    prefix: image\n"
        "compose:\n  site: cloudafrica_datacenter\n"
        "groups:\n  big: cloudafrica_cpu.cores >= 2\n" % TOKEN,
    )
    plugin.loader = DataLoader()
    plugin._read_config_data(path)
    plugin._populate([vm("a", publicIp="1.1.1.1")])
    inv = plugin.inventory
    assert [g for g in inv.groups if g.startswith("image_ubuntu")], sorted(inv.groups)
    assert "big" in inv.groups
    assert hostvars(inv, "web-1")["site"] == "jnb1"


def tag_groups(inv):
    return sorted(g for g in inv.groups if g.startswith("cloudafrica_tag_"))


def test_no_tags_means_no_tag_groups(plugin):
    inv = populate(plugin, [vm("a", publicIp="1.1.1.1", tags={})])
    assert tag_groups(inv) == []


def test_a_tag_gives_a_key_group_and_a_key_value_group(plugin):
    inv = populate(plugin, [vm("a", publicIp="1.1.1.1", tags={"env": "prod", "team": "web"})])
    assert tag_groups(inv) == [
        "cloudafrica_tag_env",
        "cloudafrica_tag_env_prod",
        "cloudafrica_tag_team",
        "cloudafrica_tag_team_web",
    ]
    assert [h.name for h in inv.groups["cloudafrica_tag_env_prod"].get_hosts()] == ["web-1"]


@pytest.mark.parametrize("value", ["", None])
def test_a_tag_without_a_value_gives_only_the_key_group(plugin, value):
    inv = populate(plugin, [vm("a", publicIp="1.1.1.1", tags={"pci": value})])
    assert tag_groups(inv) == ["cloudafrica_tag_pci"]


def tag_warnings(plugin):
    return [m for m in plugin.warnings if "same group name" in m]


@pytest.mark.parametrize(
    "first, second, group, both",
    [
        ({"cost-centre": "x"}, {"cost.centre": "x"}, "cloudafrica_tag_cost_centre", "cost-centre, cost.centre"),
        ({"env_prod": ""}, {"env": "prod"}, "cloudafrica_tag_env_prod", "env=prod, env_prod"),
        ({"env": "R&D"}, {"env": "R_D"}, "cloudafrica_tag_env_R_D", "env=R&D, env=R_D"),
    ],
)
def test_two_tags_with_one_safe_group_name_give_a_warning_naming_both(plugin, first, second, group, both):
    vms = [vm("a", publicIp="1.1.1.1", tags=first), vm("b", name="db", publicIp="1.1.1.2", tags=second)]
    inv = populate(plugin, vms)
    assert sorted(h.name for h in inv.groups[group].get_hosts()) == ["db", "web-1"]
    warned = tag_warnings(plugin)
    assert len(warned) == 1 and group in warned[0] and both in warned[0]


def test_the_same_tag_on_two_hosts_is_not_a_clash(plugin):
    populate(
        plugin,
        [
            vm("a", publicIp="1.1.1.1", tags={"cost-centre": "x"}),
            vm("b", name="db", publicIp="1.1.1.2", tags={"cost-centre": "x"}),
        ],
    )
    assert tag_warnings(plugin) == []


def test_tag_group_names_are_made_safe_and_two_hosts_share_a_group(plugin):
    vms = [
        vm("a", publicIp="1.1.1.1", tags={"cost-centre": "R&D 7"}),
        vm("b", name="db", publicIp="1.1.1.2", tags={"cost-centre": "R&D 7"}),
    ]
    inv = populate(plugin, vms)
    assert tag_groups(inv) == ["cloudafrica_tag_cost_centre", "cloudafrica_tag_cost_centre_R_D_7"]
    assert sorted(h.name for h in inv.groups["cloudafrica_tag_cost_centre"].get_hosts()) == ["db", "web-1"]


def test_cloudafrica_tags_keeps_the_keys_as_written(plugin):
    tags = {"CostCentre": "R&D", "env-name": "prod"}
    inv = populate(plugin, [vm("a", publicIp="1.1.1.1", tags=tags)])
    assert hostvars(inv, "web-1")["cloudafrica_tags"] == tags


def test_keyed_groups_can_use_the_tags_map(plugin, tmp_path):
    path = write_config(
        tmp_path,
        "token: %s\nkeyed_groups:\n  - key: cloudafrica_tags\n    prefix: t\n    separator: '__'\n" % TOKEN,
    )
    plugin.loader = DataLoader()
    plugin._read_config_data(path)
    plugin._populate([vm("a", publicIp="1.1.1.1", tags={"env": "prod"})])
    assert "t__env__prod" in plugin.inventory.groups


# -- parse: config file, fake API, cache, errors ----------------------------


def test_verify_file_wants_a_cloudafrica_yml_name(plugin, tmp_path):
    good = write_config(tmp_path, "")
    other = tmp_path / "hosts.yml"
    other.write_text("plugin: cloudafrica.cloud.inventory\n")
    assert plugin.verify_file(good) is True
    assert plugin.verify_file(str(other)) is False
    yaml_ext = tmp_path / "x.cloudafrica.yaml"
    yaml_ext.write_text("plugin: cloudafrica.cloud.inventory\n")
    assert plugin.verify_file(str(yaml_ext)) is True


def test_parse_reads_every_page_from_the_api(plugin, api, tmp_path):
    api.on(
        "GET",
        "/v1/vms",
        ok({"data": [vm("a", publicIp="1.1.1.1")], "nextCursor": "c"}),
        ok({"data": [vm("b", name="db", publicIp="1.1.1.2")]}),
    )
    path = write_config(tmp_path, "token: %s\nendpoint: %s\n" % (TOKEN, api.endpoint))
    plugin.parse(plugin.inventory, DataLoader(), path, cache=False)
    assert sorted(plugin.inventory.hosts) == ["db", "web-1"]
    assert api.requests[0]["headers"]["authorization"] == "Bearer " + TOKEN


def test_parse_reads_the_token_from_the_environment(plugin, api, tmp_path, monkeypatch):
    monkeypatch.setenv("CLOUDAFRICA_TOKEN", TOKEN)
    monkeypatch.setenv("CLOUDAFRICA_ENDPOINT", api.endpoint)
    api.on("GET", "/v1/vms", ok({"data": [vm("a", publicIp="1.1.1.1")]}))
    plugin.parse(plugin.inventory, DataLoader(), write_config(tmp_path, ""), cache=False)
    assert list(plugin.inventory.hosts) == ["web-1"]


def test_a_missing_token_is_an_error(plugin, tmp_path):
    with pytest.raises(AnsibleError, match="token is required"):
        plugin.parse(plugin.inventory, DataLoader(), write_config(tmp_path, ""), cache=False)


def test_an_http_endpoint_off_loopback_is_refused(plugin, tmp_path):
    path = write_config(tmp_path, "token: %s\nendpoint: http://api.example.com\n" % TOKEN)
    with pytest.raises(AnsibleError, match="https") as exc:
        plugin.parse(plugin.inventory, DataLoader(), path, cache=False)
    assert TOKEN not in str(exc.value)


def test_an_api_error_is_an_inventory_error_without_the_token(plugin, api, tmp_path):
    api.on("GET", "/v1/vms", problem("forbidden", 403, "missing scope read:compute"))
    path = write_config(tmp_path, "token: %s\nendpoint: %s\n" % (TOKEN, api.endpoint))
    with pytest.raises(AnsibleError) as exc:
        plugin.parse(plugin.inventory, DataLoader(), path, cache=False)
    assert "read:compute" in str(exc.value)
    assert TOKEN not in str(exc.value)


# -- tags filter --------------------------------------------------------------


def parse_with(plugin, api, tmp_path, body, cache=False):
    api.on("GET", "/v1/vms", ok({"data": [vm("a", publicIp="1.1.1.1")]}))
    path = write_config(tmp_path, "token: %s\nendpoint: %s\n%s" % (TOKEN, api.endpoint, body))
    plugin.parse(plugin.inventory, DataLoader(), path, cache=cache)
    return api.seen("GET", "/v1/vms")


def test_the_tags_option_is_sent_as_repeated_tag_filters(plugin, api, tmp_path):
    seen = parse_with(plugin, api, tmp_path, "tags:\n  - env=prod\n  - pci\n")
    assert seen[0]["query_all"]["tag"] == ["env=prod", "pci"]
    assert list(plugin.inventory.hosts) == ["web-1"]


@pytest.mark.parametrize("body", ["", "tags: []\n", "tags:\n"])
def test_no_tags_option_sends_no_tag_filter(plugin, api, tmp_path, body):
    seen = parse_with(plugin, api, tmp_path, body)
    assert "tag" not in seen[0]["query_all"]


def test_a_padded_tags_entry_is_sent_trimmed(plugin, api, tmp_path):
    seen = parse_with(plugin, api, tmp_path, "tags:\n  - ' env=prod '\n")
    assert seen[0]["query_all"]["tag"] == ["env=prod"]


@pytest.mark.parametrize("body", ["tags: ['']\n", "tags: ['  ']\n", "tags: [env=prod, '']\n"])
def test_an_empty_tags_entry_is_an_error_before_any_call(plugin, api, tmp_path, body):
    path = write_config(tmp_path, "token: %s\nendpoint: %s\n%s" % (TOKEN, api.endpoint, body))
    with pytest.raises(AnsibleError, match="tags: an entry is empty"):
        plugin.parse(plugin.inventory, DataLoader(), path, cache=False)
    assert api.requests == []


def test_a_bad_tag_filter_shows_the_apis_reason(plugin, api, tmp_path):
    api.on("GET", "/v1/vms", problem("bad-request", 400, "tag filter 'a=b=c' is not a valid key or key=value"))
    path = write_config(tmp_path, "token: %s\nendpoint: %s\ntags: ['a=b=c']\n" % (TOKEN, api.endpoint))
    with pytest.raises(AnsibleError, match="not a valid key or key=value"):
        plugin.parse(plugin.inventory, DataLoader(), path, cache=False)


def test_the_cache_is_keyed_by_the_tags_filter(plugin, api, tmp_path):
    api.on(
        "GET",
        "/v1/vms",
        ok({"data": [vm("a", publicIp="1.1.1.1")]}),
        ok({"data": [vm("b", name="db", publicIp="1.1.1.2")]}),
    )
    head = "token: %s\nendpoint: %s\ncache: true\ncache_plugin: jsonfile\ncache_connection: %s\n" % (
        TOKEN,
        api.endpoint,
        tmp_path / "cache",
    )

    def run(extra, hosts):
        path = write_config(tmp_path, head + extra)
        plugin.inventory = InventoryData()
        plugin.parse(plugin.inventory, DataLoader(), path, cache=True)
        plugin.update_cache_if_changed()  # the inventory manager does this after parse
        assert list(plugin.inventory.hosts) == hosts

    run("", ["web-1"])
    run("", ["web-1"])
    assert len(api.seen("GET", "/v1/vms")) == 1, "the same config should be served from the cache"
    run("tags: [env=prod]\n", ["db"])
    assert len(api.seen("GET", "/v1/vms")) == 2, "a changed tags filter must not read the unfiltered cache"
