# Traps

Self-checks for authors. Each line is a check that would have caught a first-round review finding.

- 2026-12-02 PR#1 (round 1): put a sentinel token in the integration config, run at `-vvv`, and grep the log for it. A task `environment:` prints the token.
- 2026-12-02 PR#1 (round 1): run an input check with every empty form of the input, including a YAML key with no value.
- 2026-12-02 PR#1 (round 1): write what a test requires from what its tasks pass, not from what the API allows in general.
- 2026-12-02 PR#1 (round 1): when you document a permission rule in one place, grep every place that lists the scopes, and add the rule to each.
- 2026-12-02 PR#1 (round 2): for each error you print, trace what its text can quote. A header error quotes the token. Test with a malformed token too.
- 2026-12-02 PR#2 (round 1): after you rewrite a function, break each rewritten line and see a test fail, not only each guard you added.
- 2026-12-02 PR#2 (round 1): when you catch an API error and raise your own, compare the failure fields with the generic handler in `module_base.py`.
- 2026-12-03 PR#4 (round 1): when you change what a shared helper returns, grep every module `RETURN` block and README line that describes that output, and update each. `vm_info` still said all keys are snake-cased.
- 2026-12-03 PR#4 (round 1): a risk you can name in your own self-check is one test away from settled. Write the test with the two inputs that collide (`env_prod` and `env=prod`). Fix it or warn, do not list it as known.

