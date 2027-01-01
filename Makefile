.PHONY: build test test_core test_scripts test_render test_ui test_simple test_update test_speed test_video test_places test_frames test_live test_sockets test_pages test_changes test_follow test_kept test_ports test_homebrew test_apps test_background test_uploads test_tube test_sound test_listen test_phone test_report package run
GAMES ?= $(HOME)/browser-test

build:
	native/build.sh

test: test_core test_scripts test_render test_ui test_simple test_update test_speed test_video test_places test_frames test_live test_sockets test_games test_pages test_changes test_follow test_kept test_ports test_homebrew test_apps test_background test_uploads test_tube test_sound test_listen test_phone test_report

test_core test_scripts test_render test_ui test_update test_speed test_video test_places test_frames test_live test_sockets test_games test_pages test_changes test_follow test_kept test_ports test_homebrew test_apps test_background test_uploads test_tube test_sound test_listen test_phone test_report:
	python3 tests/$@.py

test_simple:
	python3 tests/test_ui.py --simple

package:
	scripts/package.sh

run:
	mkdir -p $(GAMES)/gb $(GAMES)/nes
	BROWSER_ROMS=$(GAMES) python3 -B app/browser.py --window
