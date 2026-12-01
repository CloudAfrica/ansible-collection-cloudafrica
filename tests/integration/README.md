# Integration tests

`targets/cloudafrica_vm` runs against a real API. It is a manual run, not a CI job, and carries the
`unsupported` alias so `ansible-test` skips it by default.

It creates a VM, then checks `vm_info`, the inventory plugin and `vm_action` (`shutdown`, `start`, `reboot`,
`backup`, and their second runs) against it. The test VM is **not** deleted: deleting needs `protected:compute`.
The play prints the VM name and id at the end.

Set these, then run from the collection root (checked out as `ansible_collections/cloudafrica/cloud`):

```sh
export CLOUDAFRICA_ENDPOINT=<the API base URL to test against>
export CLOUDAFRICA_TOKEN=<a test-account token with read:compute, write:compute and write:backup>
export CLOUDAFRICA_TEST_OS_IMAGE_ID=<an osImageId from the image catalogue>
export CLOUDAFRICA_TEST_DATACENTER=<a datacenter slug>
export CLOUDAFRICA_TEST_VPC_ID=<a VPC id in the test account>
ansible-test integration cloudafrica_vm --allow-unsupported --venv
```

The `action-throttled` path is covered by the unit tests only: the account's ad-hoc backup interval has to be
non-zero to reach it.
