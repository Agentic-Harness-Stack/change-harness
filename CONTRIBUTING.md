# Contributing

Change Harness is in v0.1 public preview. Start with [README.md](README.md) and [docs/operations/install.md](docs/operations/install.md); read `docs/rfc/0001-change-harness.md` and `docs/reviews/0001-findings.md` before proposing changes.

## Rules

- C0 paths (`root/**`, gate code, workflows, policy, schemas, agent permissions) require the root principal.
- Do not add secrets, private keys, or real PII.
- Keep upstream integrations behind adapters; do not fork upstream projects.
- Add negative tests for authorization, replay, stale head, stacked PR, and test-change evidence.
- Use DCO sign-off.

## License

Apache-2.0.
