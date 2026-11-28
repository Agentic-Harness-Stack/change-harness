# Test fixtures

Shared, non-secret fixture data for visible tests. Do not put the main-controlled
admission tests, production keys, tokens, or root-private material here. The
admission tests live in `gate/admission-tests/`; reviewer examples live in
`examples/`.

`consumer-repo/` is a whole miniature consumer repository, not data: it is copied
to a temporary directory by `tests/test_consumer_smoke.py` and driven through
`ch bootstrap`, `ch doctor`, then `ch verify-profile`. Keep it free of `root/`,
workflows and harness config; generating those is exactly what the smoke test
checks.
