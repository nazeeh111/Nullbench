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

.PHONY: trace trace-check portable
trace:
	$(PYTHON) -B -m tools.locate

trace-check:
	$(PYTHON) -B -m tools.trace_review
	$(PYTHON) -B -m tools.trace_figure

portable:
	$(PYTHON) -B -m tools.trace_package

.PHONY: loadline load-check load-portable
loadline:
	$(PYTHON) -B -m tools.loadline

load-check: loadline
	$(PYTHON) -B -m tools.load_review
	$(NODE) tests/loadline.mjs build/loadline/Loadline.html

load-portable:
	$(PYTHON) -B -m tools.load_package
