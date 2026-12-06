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

.PHONY: source-task source-demo
source-task:
	$(PYTHON) -m http.server 8742 --bind 127.0.0.1 --directory source_memory/ui

source-demo: build/exo-robot
	$(PYTHON) -m source_memory demo build/source-demo
	build/exo-robot build/source-demo/evaluation.nor

.PHONY: optical-demo
optical-demo:
	$(PYTHON) -m source_memory.optical demo build/optical-demo
