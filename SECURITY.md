# Security Policy

## Red mode

v0.1 is an experimental L5 system. It auto-merges R0-R3 changes without a human per-PR approval. It is **not production-safe**. Use it only on repositories you can restore from scratch.

## Reporting

Report vulnerabilities privately to the maintainers. Do not open a public issue for a suspected gate bypass, key exposure, or merge-authority flaw.

## Trust boundary

The root is a solo 1-of-1 offline key. The Change Harness App may hold a merge credential. Embedded `root/` is protected by rulesets and C0 checks, but shares a repository with product code. Treat the ledger as tamper-evident, not tamper-proof, unless the platform enforces the protected ledger ref.

The M2/M3a local ledger is a single-host rehearsal journal. It is deletable, not anchored, and not an audit record. The `change-harness/verdict` check is currently structural-only and is not a merge decision; do not mark it as a required check.
