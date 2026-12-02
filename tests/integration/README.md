# Integration tests

`targets/cloudafrica_vm` runs against a real API. It is a manual run, not a CI job, and carries the
`unsupported` alias so `ansible-test` skips it by default.

It creates a VM, then checks `vm_info`, the inventory plugin and `vm_action` (`shutdown` and `start` with their
second runs, `reboot`, and `backup`) against it. The test VM is **not** deleted: deleting needs `protected:compute`.
The play prints the VM name and id at the end.

`ansible-test` does not pass your shell's environment to a target, so the inputs go in
`tests/integration/integration_config.yml`. The file holds a token: git and the collection build ignore it.

```sh
cp tests/integration/integration_config.yml.template tests/integration/integration_config.yml
# fill it in, then run from the collection root (checked out as ansible_collections/cloudafrica/cloud):
ansible-test integration cloudafrica_vm --allow-unsupported --venv
```

The token must be a test account's, at level `admin`: a `viewer` or `operator` token gets 403 on the VM create.

The `action-throttled` path is covered by the unit tests only: the account's ad-hoc backup interval has to be
non-zero to reach it.
