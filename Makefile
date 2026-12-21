.DEFAULT_GOAL := help

# Python 3.12+ is required. Override on Windows or when only `python` exists:
#   make test PYTHON=python
PYTHON ?= python3
PIP ?= $(PYTHON) -m pip
INSTALL_ARGS ?=
RUFF ?= ruff
MYPY ?= mypy
CONTROL_PLANE_IMAGE ?= change-harness-control-plane:0.1.0.dev0

.PHONY: help install test runtime validate check lint type upstream-check promotion-check control-plane-image artifact-freeze

help:
	@echo "install  - editable install with the test extra (PyNaCl) into the current Python 3.12+ environment"
	@echo "test     - install then run the full stdlib unittest suite"
	@echo "runtime  - install then run the runtime smoke tests"
	@echo "validate - install then run the schema tests"
	@echo "check    - dependency-free syntax check (compileall)"
	@echo "lint     - ruff over src/change_harness (requires: pip install ruff)"
	@echo "type     - mypy over src/change_harness (requires: pip install mypy)"
	@echo "           baseline is zero diagnostics, see mypy.ini"
	@echo "artifact-freeze - build and hash the v0.2 artifacts locally; never publishes"
	@echo "Override PYTHON / RUFF / MYPY, for example: make test PYTHON=python"

install:
	$(PIP) install -e ".[test]" $(INSTALL_ARGS)

test: install
	$(PYTHON) -m unittest discover -s tests -v

runtime: install
	$(PYTHON) -m unittest tests.e2e.test_runtime -v

validate: install
	$(PYTHON) -m unittest tests.contract.schemas.test_schemas -v

check:
	$(PYTHON) -m compileall -q src tests scripts gate tools

lint:
	@command -v $(RUFF) >/dev/null 2>&1 || { echo "ruff not found: python3 -m pip install ruff"; exit 1; }
	$(RUFF) check --config ruff.toml src/change_harness

type:
	@command -v $(MYPY) >/dev/null 2>&1 || { echo "mypy not found: python3 -m pip install mypy"; exit 1; }
	$(MYPY) --config-file mypy.ini

upstream-check:
	$(PYTHON) upstream/upstream_check.py

promotion-check:
	$(PYTHON) tools/integration_readiness.py --root . --fail-on-p0
	$(PYTHON) tools/live_pins.py --root .
	$(PYTHON) upstream/upstream_check.py
	$(PYTHON) scripts/check_workflow_boundaries.py --root .
	$(PYTHON) tools/check_trust_policy.py --root-dir . --policy root/trust-policy.json --gates root/gates.lock --trustees root/trustees.yaml --evidence-pub root/trusted-evidence.pub --permit-pub root/trusted-permit.pub
	$(PYTHON) tools/check_docs_integrity.py --root .
	$(PYTHON) tools/check_encoding.py --root .
	$(PYTHON) scripts/check_plan.py

control-plane-image:
	@source_commit="$$(git rev-parse HEAD 2>/dev/null || printf '0000000000000000000000000000000000000000')"; \
	audited_refs="$$($(PYTHON) scripts/ops/write_bundle_manifest.py --print-audited-refs --source . 2>/dev/null || true)"; \
	docker build -f deploy/control-plane/Dockerfile \
		--build-arg SOURCE_COMMIT="$$source_commit" \
		--build-arg AUDITED_REUSE_REFS="$$audited_refs" \
		-t "$(CONTROL_PLANE_IMAGE)" .

artifact-freeze:
	$(PYTHON) tools/artifact_freeze.py build --root . --output dist/freeze/v0.2 --release v0.2
