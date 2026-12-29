PYTHON ?= python3
NODE ?= node

.PHONY: lab verify test demo plans

lab:
	$(PYTHON) -B -m tools.showcase

verify:
	$(PYTHON) -B -m tools.source_check

test:
	$(PYTHON) -B -m unittest discover -v

demo: lab
	$(NODE) tests/showcase.mjs build/Nullbench.html

plans:
	$(PYTHON) -B -m tools.source_check --plans build/instruments
