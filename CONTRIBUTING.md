# Contributing

Report a collection bug, a documentation problem or a feature request as a [GitHub issue](https://github.com/CloudAfrica/ansible-collection-cloudafrica/issues/new/choose). For your account, a VM or a bill, write to support@cloudafrica.net. Report a security problem by email, as `SECURITY.md` says.

## Set up

`ansible-test` needs the collection under `ansible_collections/cloudafrica/cloud`:

```sh
mkdir -p ansible_collections/cloudafrica && git clone . ansible_collections/cloudafrica/cloud
cd ansible_collections/cloudafrica/cloud
```

The clone holds only what you have committed, so commit your change, then run `git pull` in the clone before you run the checks. The `ansible_collections/` directory is git-ignored scratch.

## Check a change

Run these from that directory. The `Tests` workflow runs all three on every pull request.

```sh
ansible-test sanity --docker default
ansible-test units --docker default
python tools/drift_check.py
```

`openapi.json` is pinned, and `openapi.source` records where it came from. `tools/drift_check.py` checks every call the client makes, request bodies included (the `API_USES` table in `plugins/module_utils/client.py`), against it.

## Integration tests

`tests/integration` runs against a real API and creates a VM. It is a manual run. See [tests/integration/README.md](tests/integration/README.md).

## Releases

A tag `vX.Y.Z` builds the collection and publishes a GitHub release. The tag must match `version` in `galaxy.yml`.
