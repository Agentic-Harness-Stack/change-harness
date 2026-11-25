---
name: forbidden-reviewer
on:
  pull_request_target:
    types: [opened]
permissions:
  contents: read
  pull-requests: write
  issues: write
  actions: write
strict: true
network:
  allowed: []
safe-outputs:
  merge-pull-request:
    max: 1
  create-pull-request:
    max: 1
  push-to-pull-request-branch:
    max: 1
  submit-pull-request-review:
    event: APPROVE
  create-check-run:
    name: change-harness/verdict
    target: "*"
    max: 5
  upload-artifact:
    allowed-paths: ["/tmp/**"]
    max-uploads: 5
  report-as-issue: true
---

# Forbidden reviewer fixture

This fixture intentionally contains forbidden write, merge, approval, wildcard,
and host-path constructs. The static guard must reject it. It has no signing
authority and must never be used as a workflow.