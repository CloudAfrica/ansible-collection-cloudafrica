# cloudafrica.cloud

Ansible collection for the [CloudAfrica](https://cloudafrica.net) public API.

| Plugin | Type | What it does |
|---|---|---|
| `cloudafrica.cloud.inventory` | inventory | Builds hosts and groups from your VMs. |
| `cloudafrica.cloud.vm_info` | module | Reads one VM, VMs by name, or all VMs. |
| `cloudafrica.cloud.vm_action` | module | Starts, shuts down, force-stops or reboots a VM, or starts a backup. |

Requires `ansible-core` 2.20 or newer. The collection has no Python dependencies beyond ansible-core.

## Install

```sh
ansible-galaxy collection install cloudafrica.cloud
```

Or list it in `requirements.yml`:

```yaml
collections:
  - name: cloudafrica.cloud
    version: ">=0.1.0"
```

## Quick start

Save this as `cloudafrica.yml`. The plugin only reads files whose name ends in `cloudafrica.yml` or `cloudafrica.yaml`.

```yaml
plugin: cloudafrica.cloud.inventory
```

```sh
export CLOUDAFRICA_TOKEN=cak_...
ansible-inventory -i cloudafrica.yml --graph
ansible localhost -m cloudafrica.cloud.vm_info
ansible localhost -m cloudafrica.cloud.vm_action -a "name=web-1 action=start"
```

See *Authentication* below for the token's scopes and level.

## Authentication

Create a service-account token (`cak_…`) in the Developer section of the customer portal. The plugins read it from
`CLOUDAFRICA_TOKEN`, or from the `token` option. Never commit a token. `CLOUDAFRICA_ENDPOINT` or the `endpoint` option
override the default `https://api.cloudafrica.net`, without `/v1`. An `http` endpoint is accepted only for `localhost` or
a loopback address.

Scopes: `read:compute` for the inventory and `vm_info`; `write:compute` for `start`, `shutdown`, `force_stop` and
`reboot`; `write:backup` for `backup`. `vm_action` also needs `read:compute`, to read the VM first.

Level: a service-account token also needs one. `Viewer` is enough for the inventory and `vm_info`. `vm_action` needs
`Operator`. A token with no level reaches nothing.

## Tags

A VM's tags are the host variable `cloudafrica_tags`, a map from key to value. A VM is in the group
`cloudafrica_tag_<key>` for each tag, and in `cloudafrica_tag_<key>_<value>` for each tag that has a value. Group names are made safe, so two different tags can share one group (`cost-centre`
and `cost.centre`, or the key `env_prod` and `env=prod`). The plugin then shows a warning. To list
only some VMs, set `tags` in the inventory file. The API applies it. A VM must match every entry.

```yaml
plugin: cloudafrica.cloud.inventory
tags: [env=prod, team]   # key=value, or a key alone
```

## Examples and options

Every plugin documents its options and carries examples. Read them with `ansible-doc`:

```sh
ansible-doc -t inventory cloudafrica.cloud.inventory
ansible-doc cloudafrica.cloud.vm_info
ansible-doc cloudafrica.cloud.vm_action
```

The same text is in [`plugins/`](https://github.com/CloudAfrica/ansible-collection-cloudafrica/tree/main/plugins).

## Contribute

See [CONTRIBUTING.md](https://github.com/CloudAfrica/ansible-collection-cloudafrica/blob/main/CONTRIBUTING.md) to run the tests. Report a collection bug, a documentation problem or a feature request as a [GitHub issue](https://github.com/CloudAfrica/ansible-collection-cloudafrica/issues/new/choose). For your account, a VM or a bill, write to support@cloudafrica.net. Report a security problem to the same address, as [SECURITY.md](https://github.com/CloudAfrica/ansible-collection-cloudafrica/blob/main/SECURITY.md) says.

## Licence

GPL-3.0-or-later. See `COPYING`.
