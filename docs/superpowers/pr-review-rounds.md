# PR review rounds

| date | branch | round | mode | agents | wall | gating | optional / pre-existing | origin | rule | outcome |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-02 | CA-5739 fix/ca-5739-integration-target | 1 | panel | 14 | 5m02s | 0 blocker, 1 should-fix | 3 / 5 | original-diff | legacy | gating |
| 2026-12-02 | CA-5739 fix/ca-5739-integration-target | 2 | fix-gate | 6 | 6m37s | 0 blocker, 1 should-fix | 0 / 1 | latest-delta | legacy | advisory |
| 2026-12-02 | CA-5739 fix/ca-5739-backup-reason-drift-bodies | 1 | panel | 13 | 3m17s | 0 blocker, 0 should-fix | 2 / 0 | original-diff | legacy | clean |
| 2026-12-03 | CA-5739 feature/ca-5739-tags | 1 | panel | 14 | 2m48s | 0 blocker, 2 should-fix | 2 / 0 | original-diff | legacy | gating |
| 2026-12-03 | CA-5739 feature/ca-5739-tags | 2 | fix-gate | 6 | 3m45s | 0 blocker, 0 should-fix | 0 / 0 | latest-delta | legacy | clean |

## Per-mandate yield (raised / confirmed / refuted / pre-existing)

| round | mandate | raised | confirmed | refuted | pre-existing |
|---|---|---|---|---|---|
| 1 | silent-failure | 4 | 1 | 0 | 3 |
| 1 | code-quality | 1 | 0 | 1 | 0 |
| 1 | comments | 3 | 2 | 0 | 1 |
| 1 | tests | 1 | 0 | 0 | 1 |
| 1 | senior-generalist | 1 | 1 | 0 | 0 |
| 2 | reconcile-critic | 2 | 1 | 0 | 1 |
| 1 (backup-reason) | silent-failure | 1 | 1 | 0 | 0 |
| 1 (backup-reason) | code-quality | 1 | 1 | 0 | 0 |
| 1 (backup-reason) | comments | 0 | 0 | 0 | 0 |
| 1 (backup-reason) | tests | 1 | 1 | 0 | 0 |
| 1 (backup-reason) | senior-generalist | 1 | 1 | 0 | 0 |

## Notes

- Both rounds: every reviewer recalled its full criteria; no mandate cut, no finding unverified, no model pin override.
- Round 1: the author self-check missed that a block-level `environment:` prints the token at `-vvv`.
- Round 2: the fix for a hidden create error re-printed a `no_log` result. Trace what a printed error can quote.
- backup-reason, round 1: every reviewer recalled its full criteria; no mandate cut, no finding unverified. Both optionals fixed in the branch.
- tags, round 1: every reviewer recalled its full criteria; no mandate cut, no finding unverified. Both should-fix items fixed in the branch; both optionals (null tag value, padded entry) got tests.
- tags, round 2: clean. The reconcile-critic raised one finding (vpc and dc groups can clash the same way) and the verify pass refuted it as pre-existing and out of scope.
