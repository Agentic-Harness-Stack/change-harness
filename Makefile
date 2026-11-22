.PHONY: test validate

test:
	python -m unittest discover -s tests -v

validate:
	python -m unittest tests.test_schemas -v
