# gh-aw Phase-0 tools

- `check_workflow.py`: static, dependency-free guard for keyless gh-aw reviewer sources.
- It is intentionally not a YAML parser; it fails closed on merge/PR-write/APPROVE/secrets/write permissions/check-name takeover.
- It does not install, compile, sign, or run gh-aw.
- C0/root approval is required before using gh-aw in a gate path.
