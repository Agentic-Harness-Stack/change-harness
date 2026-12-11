# D5 Control-plane/custody — owner decision

Status: **owner-approved (2026-12-11)**.

Decision: quarantine. No production publisher/merger/HSM/KMS/HA claim; the
control plane remains experimental and must fail closed when the store is
missing. Do not promote it to a gate dependency.

Affected: control-plane service/Remote UI, ADR 0041/0043/0044, product,
security, service README. Implementation remains gated.


Implementation: missing-store fail-closed and ch server --check readiness merged in #844. Quarantine and no production publisher/merger remain.
