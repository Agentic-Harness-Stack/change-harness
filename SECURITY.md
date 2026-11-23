# Security Policy

## Red mode

v0.1 is an experimental preview. It currently auto-merges only R0 docs without a human per-PR approval; R1-R3 are rejected until agent quorum and independent attestation are implemented. It is **not production-safe**. Use it only on repositories you can restore from scratch.

## Reporting

Report vulnerabilities privately through GitHub's private vulnerability reporting when that channel is enabled: <https://github.com/Agentic-Harness-Stack/change-harness/security/advisories/new>. Do not open a public issue for a suspected gate bypass, key exposure, or merge-authority flaw, and do not include secrets, private keys, tokens, or personal data in a public channel. If the advisory form returns 404, private vulnerability reporting is not enabled; maintainers must enable "Private vulnerability reporting" in the repository security settings. There is no response-time commitment.

## Trust boundary

The root is a solo 1-of-1 offline key. The Change Harness App may hold a merge credential. Embedded `root/` is protected by rulesets and C0 checks, but shares a repository with product code. Treat the ledger as tamper-evident, not tamper-proof, unless the platform enforces the protected ledger ref.

The local ledger is a single-host rehearsal journal; it is not a durable audit record. The `change-harness/verdict` check is App-owned and required. The merge job verifies a signed verdict report before calling the merger. Do not fake `signatures_verified` or `success`.
