PYTHON ?= $(shell command -v python3 >/dev/null 2>&1 && echo python3 || echo python)

.PHONY: test validate runtime upstream-check

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v

runtime:
	PYTHONPATH=src $(PYTHON) -m unittest tests.test_runtime -v

validate:
	PYTHONPATH=src $(PYTHON) -m unittest tests.test_schemas -v

upstream-check:
	$(PYTHON) upstream/upstream_check.py
