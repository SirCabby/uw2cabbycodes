# uw2cabbycodes - Ultima Underworld II save editor (Python + Qt, nothing to compile)
PY ?= python3

# Per-machine paths, kept out of git: copy config.mk.example to config.mk and set
# them there (or pass them on the command line). They may contain spaces and are
# only ever used quoted below.
#   SAVES        folder with SAVE1..SAVE4 (default: the folder above this one)
#   GAME         game data: install folder, DATA folder or CD image (game.gog)
#   INSTALL_DIR  where `make install` puts a ready-to-run copy of the editor
SAVES       ?= ..
GAME        ?=
INSTALL_DIR ?=
-include config.mk

export PYTHONDONTWRITEBYTECODE = 1

.PHONY: run test check builtin install

run:            ## start the editor on $(SAVES)
	$(PY) uw2editor.py "$(SAVES)"

test:           ## unit + headless GUI tests (real saves are only ever read)
	UW2_SAVES="$(SAVES)" UW2_GAME="$(GAME)" QT_QPA_PLATFORM=offscreen $(PY) -m unittest discover -s tests

check:          ## verify every save in $(SAVES) reads and re-encodes identically
	$(PY) -m uw2save check "$(SAVES)"

builtin:        ## (re)generate the fallback item tables from $(GAME); not kept in git
	@test -n "$(GAME)" || { echo "Set GAME in config.mk (the game folder or game.gog)"; exit 1; }
	$(PY) tools/gen_builtin.py "$(GAME)"

install:        ## copy the editor to $(INSTALL_DIR) and verify the copy
	@test -n "$(INSTALL_DIR)" || { echo "Set INSTALL_DIR in config.mk (e.g. <your save folder>/uw2-save-editor)"; exit 1; }
	@test -f uw2save/builtin_data.py || $(MAKE) --no-print-directory builtin || echo "(installing without built-in item tables)"
	$(PY) tools/install.py "$(INSTALL_DIR)"
