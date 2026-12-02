# PR review rounds

| date | branch | round | mode | agents | wall | gating | optional / pre-existing | origin | rule | outcome |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-02 | CA-5739 fix/ca-5739-integration-target | 1 | panel | 14 | 5m02s | 0 blocker, 1 should-fix | 3 / 5 | original-diff | legacy | gating |
| 2026-12-02 | CA-5739 fix/ca-5739-integration-target | 2 | fix-gate | 6 | 6m37s | 0 blocker, 1 should-fix | 0 / 1 | latest-delta | legacy | advisory |

## Per-mandate yield (raised / confirmed / refuted / pre-existing)

| round | mandate | raised | confirmed | refuted | pre-existing |
|---|---|---|---|---|---|
| 1 | silent-failure | 4 | 1 | 0 | 3 |
| 1 | code-quality | 1 | 0 | 1 | 0 |
| 1 | comments | 3 | 2 | 0 | 1 |
| 1 | tests | 1 | 0 | 0 | 1 |
| 1 | senior-generalist | 1 | 1 | 0 | 0 |
| 2 | reconcile-critic | 2 | 1 | 0 | 1 |

## Notes

- Both rounds: every reviewer recalled its full criteria; no mandate cut, no finding unverified, no model pin override.
- Round 1: the author self-check missed that a block-level `environment:` prints the token at `-vvv`.
- Round 2: the fix for a hidden create error re-printed a `no_log` result. Trace what a printed error can quote.
