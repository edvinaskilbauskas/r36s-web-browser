.PHONY: build test test_core test_scripts test_render test_ui test_simple package run
GAMES ?= $(HOME)/browser-test

build:
	native/build.sh

test: test_core test_scripts test_render test_ui test_simple

test_core test_scripts test_render test_ui:
	python3 tests/$@.py

test_simple:
	python3 tests/test_ui.py --simple

package:
	scripts/package.sh

run:
	mkdir -p $(GAMES)/gb $(GAMES)/nes
	BROWSER_ROMS=$(GAMES) python3 -B app/browser.py --window
