# Source

`src/change_harness/` is the installable Python package: domain model, policy
and admission, verification, permit/ledger logic, forge adapters, and the CLI.

The package is currently flat. ADR 0001 targets
`src/change_harness/{domain,ports,application,adapters,cli}` after behavior
extraction; do not create empty layer directories ahead of the move. Gate-critical
modules are listed explicitly in `policies/change-harness.policy.json` and pinned
by `scripts/check_trust_policy.py`. Ordinary modules are R2.
