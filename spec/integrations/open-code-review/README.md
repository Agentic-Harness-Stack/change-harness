# Open Code Review conformance

These fixtures exercise the existing reviewer-output parser, not an OCR SDK.

- `findings.json`: OCR-style JSON findings with one error.
- `findings.sarif`: SARIF 2.1.0 with one error result.
- Both must parse to a `REJECT` verdict and one finding; prose-only output is
  rejected by the parser.
- The connector is advisory. A quorum entry requires a signed attestation
  (mode A/C), independence claims, and a subject bound to the reviewed head/tree.
