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

.PHONY: fieldcheck field-review field-portable field-native
fieldcheck:
	$(PYTHON) -B -m tools.fieldcheck

field-review: fieldcheck
	$(PYTHON) -B -m tools.field_review
	$(PYTHON) -B -m tools.field_cover --check
	$(PYTHON) -B -m tools.field_figure --check
	$(NODE) tests/fieldcheck.mjs build/fieldcheck/Fieldcheck.html
	$(NODE) tests/field-calendar.mjs

field-portable:
	$(PYTHON) -B -m tools.field_pack

field-native:
	mkdir -p build
	$(CXX) -std=c++17 -Wall -Wextra -Werror -O2 instruments/field_decoder.cpp tests/field-decoder.cpp -o build/check-decoder
	$(CXX) -std=c++17 -Wall -Wextra -Werror -O2 instruments/field_meter.cpp -o build/field-meter
	$(CXX) -std=c++17 -Wall -Wextra -Werror -O2 instruments/field_gate.cpp tests/field-gate.cpp -o build/check-gate
	build/check-gate
	build/check-decoder < /dev/null
