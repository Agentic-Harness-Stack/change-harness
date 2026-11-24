.PHONY: test validate upstream-check

test:
	PYTHONPATH=src python -m unittest discover -s tests -v

runtime:
	PYTHONPATH=src python -m unittest tests.test_runtime -v

validate:
	PYTHONPATH=src python -m unittest tests.test_schemas -v

upstream-check:
	python upstream/upstream_check.py
