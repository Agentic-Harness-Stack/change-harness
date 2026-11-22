.PHONY: test validate

test:
	PYTHONPATH=src python -m unittest discover -s tests -v

validate:
	PYTHONPATH=src python -m unittest tests.test_schemas -v
