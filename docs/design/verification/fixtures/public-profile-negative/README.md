# Public schema negative fixtures

Status: **draft design fixtures**, 2026-12-13. Each file is intentionally
invalid for the named published schema; tests assert rejection.

| Fixture | Schema | Expected failure |
|---|---|---|
| `collection-missing-ledger-digest.json` | EvidenceCollection | missing required `ledger_checkpoint_digest` |
| `collection-invalid-signer-kind.json` | EvidenceCollection | signer kind outside the enum |
| `decision-invalid-verdict.json` | DecisionReceipt | `PASS` is not a gate verdict |
| `landing-missing-permit.json` | LandingReceipt | missing required `permit_digest` |
| `bundle-decision-missing-receipt.json` | VerificationBundle | decision bundle lacks a decision receipt |
