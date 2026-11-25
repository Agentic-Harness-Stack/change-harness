.DEFAULT_GOAL := help

# Python 3.12+ is required. Override on Windows or when only `python` exists:
#   make test PYTHON=python
PYTHON ?= python3
PIP ?= $(PYTHON) -m pip
INSTALL_ARGS ?=

.PHONY: help install test runtime validate lint type upstream-check

help:
	@echo "install  - editable install into the current Python 3.12+ environment"
	@echo "test     - install then run the full stdlib unittest suite"
	@echo "runtime  - install then run the runtime smoke tests"
	@echo "validate - install then run the schema tests"
	@echo "lint     - dependency-free syntax check (compileall)"
	@echo "type     - dependency-free compile check; no external type checker pinned"
	@echo "Override PYTHON, for example: make test PYTHON=python"

install:
	$(PIP) install -e . $(INSTALL_ARGS)

test: install
	$(PYTHON) -m unittest discover -s tests -v

runtime: install
	$(PYTHON) -m unittest tests.test_runtime -v

validate: install
	$(PYTHON) -m unittest tests.test_schemas -v

lint:
	$(PYTHON) -m compileall -q src tests scripts gate

type:
	@echo "type: no external type checker is pinned; install mypy separately and run it against src/."
	$(PYTHON) -m compileall -q src

upstream-check:
	$(PYTHON) upstream/upstream_check.py