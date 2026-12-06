PYTHON ?= python3
CC ?= cc
CFLAGS ?= -std=c99 -Wall -Wextra -Werror -O2
IVERILOG ?= iverilog
VVP ?= vvp

.PHONY: demo test rtl
build:
	mkdir -p build

build/exo-robot: robot/replay.c | build
	$(CC) $(CFLAGS) $< -lm -o $@

demo: build/exo-robot
	$(PYTHON) -m engram demo build/demo.exo
	$(PYTHON) -m engram erp build/demo.exo
	$(PYTHON) -m engram program build/demo.exo build/demo.nor
	build/exo-robot build/demo.nor

test: build/exo-robot
	$(PYTHON) -m unittest discover -s tests -v

rtl: | build
	$(IVERILOG) -g2012 -s tb_replay -o build/replay.vvp chip/exo_replay.sv chip/tb_replay.sv
	$(VVP) build/replay.vvp
