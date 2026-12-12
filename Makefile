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

.PHONY: robot-demo
robot-demo: | build
	$(PYTHON) -m tools.robot_demo
	cmp build/robot-demo/replay.json docs/robot-demo/replay.json
	cmp build/robot-demo/seal.json site/robot/seal.json
	node --test tests/robot_demo.test.mjs
	$(PYTHON) -m tools.check_robot_demo

.PHONY: robot-archive-cases
robot-archive-cases: | build
	$(PYTHON) -m tools.robot_archive_cases
	cmp build/robot-cases/audit.json docs/robot-cases/audit.json
	node --test tests/robot_demo.test.mjs
	$(PYTHON) -m tools.check_robot_demo --cases
	cmp build/robot-cases/browser.json docs/robot-cases/browser.json

.PHONY: robot-single-retry
robot-single-retry: | build
	$(PYTHON) -m tools.robot_single_retry prepare
	$(PYTHON) -m tools.robot_retry_replay
	cmp build/robot-single-retry/replay.json docs/robot-single-retry/replay.json
	cmp build/robot-single-retry/seal.json site/robot/cases/retry/seal.json
	node --test tests/robot_demo.test.mjs tests/robot_single_retry.test.mjs
	$(PYTHON) -m tools.check_robot_demo --retry

.PHONY: robot-days
robot-days: | build
	$(PYTHON) -m tools.robot_days_capture
	cmp build/robot-days/blind.json docs/robot-days/blind.json
	$(PYTHON) -m tools.robot_days_replay
	cmp build/robot-days/replay.json docs/robot-days/replay.json
	cmp build/robot-days/pairs.json docs/robot-days/pairs.json
	cmp build/robot-days/seal.json site/robot/cases/days/seal.json
	$(PYTHON) -m tools.robot_days_replay --verify-published
	node --test tests/robot_demo.test.mjs tests/robot_single_retry.test.mjs tests/robot_days.test.mjs
	$(PYTHON) -m tools.check_robot_demo --days

.PHONY: robot-banks
robot-banks: | build
	$(PYTHON) -m tools.robot_banks_capture
	cmp build/robot-banks/blind.json docs/robot-banks/blind.json
	$(PYTHON) -m tools.robot_banks_replay
	cmp build/robot-banks/replay.json docs/robot-banks/replay.json
	cmp build/robot-banks/audit.json docs/robot-banks/audit.json
	cmp build/robot-banks/seal.json site/robot/cases/banks/seal.json
	$(PYTHON) -m tools.check_robot_banks
	node --test tests/robot*.test.mjs
	$(PYTHON) -m tools.check_robot_demo --banks

.PHONY: sam-town sam-town-replay
SAM_TOWN_PIN = caf8ebcc0415693a23b8b3b63c56d462e740608133a7936618c20fec2bad4d77
sam-town: | build
	shasum -a 256 -c docs/sam-town/lock.sha256
	$(PYTHON) -m tools.sam_town_score --pin $(SAM_TOWN_PIN)
	cmp build/sam-town/score.json docs/sam-town/score.json
	node --test tests/robot_town*.test.mjs

sam-town-replay: sam-town
	@set -e; dir=$$(mktemp -d build/sam-town/replay.XXXXXX)/run; \
	echo "Replaying in $$dir"; \
	$(PYTHON) -m tools.sam_town collect --out $$dir; \
	for b in a b; do \
	    for log in world.json decisions.jsonl swap.jsonl; do cmp $$dir/$$b-$$log docs/sam-town/$$b-$$log; done; \
	    gzip -dc site/robot/town/log/$$b.bin > $$dir/original.nor; \
	    gzip -dc $$dir/$$b.bin > $$dir/replayed.nor; \
	    cmp $$dir/original.nor $$dir/replayed.nor; \
	done; \
	pin=$$(shasum -a 256 $$dir/receipt.json | cut -d' ' -f1); \
	$(PYTHON) -m tools.sam_town_score --doc $$dir --images $$dir --pin $$pin --out $$dir/score.json; \
	cmp $$dir/score.json docs/sam-town/score.json

.PHONY: sam-century sam-century-replay
SAM_CENTURY_PIN = 1d0e0ec3dd8ca540604d5e2bb8784216fbca2278be0f2170d73d57fa6ee896bd
sam-century: | build
	shasum -a 256 -c docs/sam-century/lock.sha256
	$(PYTHON) -m tools.sam_century_score --pin $(SAM_CENTURY_PIN)
	cmp build/sam-century/score.json docs/sam-century/score.json
	node --test tests/robot_century*.test.mjs

sam-century-replay: sam-century
	@set -e; dir=$$(mktemp -d build/sam-century/replay.XXXXXX)/run; \
	echo "Replaying in $$dir"; \
	$(PYTHON) -m tools.sam_century collect --out $$dir; \
	for b in a b; do \
	    cmp $$dir/$$b-world.json docs/sam-century/$$b-world.json; \
	    cmp $$dir/$$b-decisions.jsonl docs/sam-century/$$b-decisions.jsonl; \
	    gzip -dc site/robot/room/century/log/$$b.bin > $$dir/original.nor; \
	    gzip -dc $$dir/$$b.bin > $$dir/replayed.nor; \
	    cmp $$dir/original.nor $$dir/replayed.nor; \
	done; \
	pin=$$(shasum -a 256 $$dir/receipt.json | cut -d' ' -f1); \
	$(PYTHON) -m tools.sam_century_score --doc $$dir --images $$dir --pin $$pin --out $$dir/score.json; \
	cmp $$dir/score.json docs/sam-century/score.json

.PHONY: sam-handoff sam-handoff-replay
SAM_HANDOFF_PIN = a2dbe5c80dee59129321c849893e62384cd0f98b255ed6876ad8891219d19208
sam-handoff: | build
	shasum -a 256 -c docs/sam-handoff/lock.sha256
	$(PYTHON) -m tools.sam_handoff_score --pin $(SAM_HANDOFF_PIN)
	cmp build/sam-handoff/score.json docs/sam-handoff/score.json
	$(PYTHON) -m unittest discover -s tests -p 'test_sam_handoff.py'
	node --test tests/robot_handoff*.test.mjs

sam-handoff-replay: sam-handoff
	@set -e; dir=$$(mktemp -d build/sam-handoff/replay.XXXXXX)/run; \
	echo "Replaying in $$dir"; \
	$(PYTHON) -m tools.sam_handoff collect --out $$dir; \
	cmp $$dir/world.json docs/sam-handoff/world.json; \
	cmp $$dir/decisions.jsonl docs/sam-handoff/decisions.jsonl; \
	for image in site/robot/room/relay/log/*.bin; do \
	    gzip -dc "$$image" > "$$dir/original.nor"; \
	    gzip -dc "$$dir/$${image##*/}" > "$$dir/replayed.nor"; \
	    cmp "$$dir/original.nor" "$$dir/replayed.nor"; \
	done; \
	pin=$$(shasum -a 256 $$dir/receipt.json | cut -d' ' -f1); \
	$(PYTHON) -m tools.sam_handoff_score --doc $$dir --images $$dir --pin $$pin --out $$dir/score.json; \
	cmp $$dir/score.json docs/sam-handoff/score.json

.PHONY: sam-room sam-room-replay
SAM_ROOM_PIN = 382ce5a9f8f938fdd58512a7c31da1590a475e370c3a5fbdf4aca35d967117bc
sam-room: | build
	$(PYTHON) -m tools.sam_room_score --pin $(SAM_ROOM_PIN)
	cmp build/sam-room/score.json docs/sam-room/score.json
	$(PYTHON) -m unittest discover -s tests -p 'test_sam_room.py'
	node --test tests/robot_room.test.mjs

sam-room-replay: sam-room
	@set -e; dir=$$(mktemp -d build/sam-room/replay.XXXXXX)/run; 	echo "New run in $$dir"; 	$(PYTHON) -m tools.sam_room collect --out $$dir; 	cmp $$dir/world.json docs/sam-room/world.json; 	cmp $$dir/decisions.jsonl docs/sam-room/decisions.jsonl; 	$(PYTHON) -c 'import gzip,sys,pathlib; p=pathlib.Path(sys.argv[1]); assert all(gzip.decompress(f.read_bytes())==gzip.decompress((p/f.name).read_bytes()) for f in pathlib.Path("site/robot/room/log").glob("*.bin"))' $$dir; 	pin=$$($(PYTHON) -c 'from hashlib import sha256; import sys; print(sha256(open(sys.argv[1],"rb").read()).hexdigest())' $$dir/receipt.json); 	$(PYTHON) -m tools.sam_room_score --doc $$dir --images $$dir --pin $$pin --out $$dir/score.json

.PHONY: sam-storage sam-storage-replay
SAM_LOG = site/robot/sam/runs.jsonl
SAM_PIN = 68ea0c34193439baf7a781a909fc6ae22cea0164b887445310842b6b337ba508
sam-storage: | build
	$(PYTHON) -m tools.sam_storage_score $(SAM_LOG) --sha256 $(SAM_PIN)
	cmp build/sam-storage/score.json site/robot/sam/score.json
	$(PYTHON) -m unittest discover -s tests -p 'test_sam_storage.py'
	node --test tests/robot*.test.mjs

sam-storage-replay: sam-storage
	@set -e; dir=$$(mktemp -d build/sam-storage/replay.XXXXXX); \
	echo "New run in $$dir"; \
	$(PYTHON) -m tools.sam_storage_bench --log $$dir/runs.jsonl; \
	pin=$$($(PYTHON) -c 'from hashlib import sha256; import sys; print(sha256(open(sys.argv[1],"rb").read()).hexdigest())' $$dir/runs.jsonl); \
	echo "$$pin" > $$dir/runs.sha256; \
	$(PYTHON) -m tools.sam_storage_score $$dir/runs.jsonl --sha256 $$pin --out $$dir/score.json

.PHONY: robot-recovery
robot-recovery: | build
	$(PYTHON) -m tools.robot_recovery
	cmp build/robot-recovery/audit.json docs/robot-recovery/audit.json
	cmp build/robot-recovery/pending.json docs/robot-days/replay.json
	cmp build/robot-recovery/restored.json docs/robot-banks/replay.json
	node --test tests/robot*.test.mjs
	$(PYTHON) -m tools.check_robot_demo --recovery

.PHONY: simulated-paired-recall
RECALL_BENCH = build/simulated-paired-recall
RECALL_REF = docs/simulated-paired-recall

simulated-paired-recall: | build
	$(PYTHON) -m tools.simulated_paired_recall prepare $(RECALL_BENCH)
	$(PYTHON) -m tools.simulated_paired_recall score $(RECALL_BENCH) $(RECALL_REF)/receipt.json
	$(PYTHON) -m tools.simulated_paired_recall compare $(RECALL_BENCH) $(RECALL_REF)/results.json

RETEST_BENCH = build/paired-recall-retest
RETEST_REF = docs/paired-recall-retest

.PHONY: simulated-paired-recall-retest
simulated-paired-recall-retest: | build
	$(PYTHON) -m tools.simulated_paired_recall prepare $(RETEST_BENCH) --retest
	$(PYTHON) -m tools.simulated_paired_recall score $(RETEST_BENCH) $(RETEST_REF)/receipt.json --retest
	$(PYTHON) -m tools.simulated_paired_recall compare $(RETEST_BENCH) $(RETEST_REF)/results.json

REVERSE_AUDIT_BENCH = build/paired-reverse-audit
REVERSE_REPLICATION_BENCH = build/paired-reverse-replication

.PHONY: paired-reverse-audit paired-reverse-replication
paired-reverse-audit: reverse_directory = $(REVERSE_AUDIT_BENCH)
paired-reverse-replication: reverse_directory = $(REVERSE_REPLICATION_BENCH)
paired-reverse-replication: reverse_options = --replication
paired-reverse-audit paired-reverse-replication: | build
	$(PYTHON) -m tools.paired_reverse_audit original $(reverse_directory) $(reverse_options)
	$(PYTHON) -m tools.paired_reverse_audit select $(reverse_directory) $(reverse_options)
	$(PYTHON) -m tools.paired_reverse_audit audit $(reverse_directory) $(reverse_options)
	$(PYTHON) -m tools.paired_reverse_audit score $(reverse_directory) $(reverse_options)
	$(PYTHON) -m tools.paired_reverse_audit compare $(reverse_directory) $(reverse_options)

BIAS_DIRECTION_BENCH = build/paired-bias-probe

.PHONY: paired-bias-probe
paired-bias-probe: | build
	$(PYTHON) -m tools.paired_bias_direction original $(BIAS_DIRECTION_BENCH)
	$(PYTHON) -m tools.paired_bias_direction probe $(BIAS_DIRECTION_BENCH)
	$(PYTHON) -m tools.paired_bias_direction score $(BIAS_DIRECTION_BENCH)
	$(PYTHON) -m tools.paired_bias_direction compare $(BIAS_DIRECTION_BENCH)

.PHONY: known-direction-kit
known-direction-kit: | build
	$(PYTHON) -m tools.package_device_intake build/engram-exo-device-intake.zip

AGREEMENT_BENCH = build/paired-recall-agreement

.PHONY: paired-recall-agreement
paired-recall-agreement: | build
	$(PYTHON) -m tools.paired_recall_agreement prepare $(RETEST_BENCH) $(AGREEMENT_BENCH)
	$(PYTHON) -m tools.paired_recall_agreement score $(RETEST_BENCH) $(AGREEMENT_BENCH)
	$(PYTHON) -m tools.paired_recall_agreement compare $(RETEST_BENCH) $(AGREEMENT_BENCH)

INTERRUPTION_BENCH = build/paired-recall-interruption
INTERRUPTION_REF = docs/paired-recall-interruption

.PHONY: simulated-paired-recall-interruption
simulated-paired-recall-interruption: | build
	$(PYTHON) -m tools.paired_recall_interruption prepare $(INTERRUPTION_BENCH)
	$(PYTHON) -m tools.paired_recall_interruption score $(INTERRUPTION_BENCH) $(INTERRUPTION_REF)/receipt.json
	cmp $(INTERRUPTION_BENCH)/score.json $(INTERRUPTION_REF)/score.json

.PHONY: simulated-nor-bench
simulated-nor-bench: demo active-packet-demo
	$(PYTHON) -m unittest discover -s tests -p 'test_packet_bank.py' -v
	$(PYTHON) -m unittest discover -s tests -p 'test_spi_bank.py' -v
	$(PYTHON) -m unittest discover -s tests -p 'test_file_spi.py' -v
	$(PYTHON) -m tools.simulated_nor_bench run build/simulated-nor-bench

rtl: | build
	$(IVERILOG) -g2012 -s tb_replay -o build/replay.vvp chip/exo_replay.sv chip/tb_replay.sv
	$(VVP) build/replay.vvp

.PHONY: source-task source-demo
SITE_PORT ?= 8774
.PHONY: site
site:
	$(PYTHON) -m tools.build_overview
	$(PYTHON) -m http.server $(SITE_PORT) --bind 127.0.0.1 --directory site

source-task:
	$(PYTHON) -m http.server 8742 --bind 127.0.0.1 --directory source_memory/ui

source-demo: build/exo-robot
	$(PYTHON) -m source_memory demo build/source-demo
	build/exo-robot build/source-demo/evaluation.nor

.PHONY: optical-demo
optical-demo:
	$(PYTHON) -m source_memory.optical demo build/optical-demo

PAIRED_DEMO = build/paired-packet-retry-demo
FROZEN_DEMO = build/frozen-03ac
SYNTHETIC_SENDER = --subject-id synthetic --timestamp-utc 2000-01-01T00:00:00Z

.PHONY: active-send-archive active-send-archive-frozen
active-send-archive: paired-packet-demo
	$(PYTHON) -m tools.active_send_archive $(PAIRED_DEMO)/predictions.json $(PAIRED_DEMO)/waveform.exo $(SYNTHETIC_SENDER) --receipt docs/paired-packet-retry-fixture.json --output build/active-send-archive.json

active-send-archive-frozen: | build
	$(PYTHON) -m tools.paired_packet_demo $(FROZEN_DEMO)/paired --frozen
	$(PYTHON) -m tools.active_send_archive $(FROZEN_DEMO)/paired/predictions.json $(FROZEN_DEMO)/paired/waveform.exo $(SYNTHETIC_SENDER) --receipt docs/paired-packet-fixture.json --output $(FROZEN_DEMO)/active-send-archive.json
	cd $(FROZEN_DEMO) && echo 'bd75dccf8f6be062f922346d50e7c1889ae89d9054733a8d6fe1a169a56f90b8  active-send-archive.json' | shasum -a 256 -c -

.PHONY: downstream-demo
downstream-demo: active-send-archive active-send-archive-frozen
	$(PYTHON) -m tools.downstream_demo build/active-send-archive.json $(FROZEN_DEMO)/active-send-archive.json build/downstream-results.json

RETRY_RUN = build/retry-simulation
RETRY_REFERENCE = docs/retry-simulation

.PHONY: retry-simulation
retry-simulation: active-send-archive
	$(PYTHON) -m tools.retry_simulation pilot $(RETRY_RUN)/pilot --archive-report build/active-send-archive.json
	$(PYTHON) -m tools.retry_score pilot $(RETRY_RUN)/pilot $(RETRY_REFERENCE)/pilot/receipt.json $(RETRY_RUN)/pilot-score.json
	cmp $(RETRY_REFERENCE)/pilot-score.json $(RETRY_RUN)/pilot-score.json
	$(PYTHON) -m tools.retry_simulation batch $(RETRY_RUN)/batch
	$(PYTHON) -m tools.retry_score batch $(RETRY_RUN)/batch $(RETRY_REFERENCE)/batch/receipt.json $(RETRY_RUN)/batch-score.json
	cmp $(RETRY_REFERENCE)/batch-score.json $(RETRY_RUN)/batch-score.json

BUDGET_RUN = build/budget-handoff
BUDGET_REFERENCE = docs/budget-handoff

.PHONY: budget-handoff
budget-handoff: | build
	$(PYTHON) -m tools.budget_stress $(BUDGET_RUN)/stress
	$(PYTHON) -m tools.budget_score $(BUDGET_RUN)/stress $(BUDGET_REFERENCE)/stress/receipt.json $(BUDGET_RUN)/stress-score.json
	cmp $(BUDGET_REFERENCE)/stress-score.json $(BUDGET_RUN)/stress-score.json
	$(PYTHON) -m tools.episode_handoff predict $(BUDGET_RUN)/episode
	$(PYTHON) -m tools.episode_score $(BUDGET_RUN)/episode $(BUDGET_REFERENCE)/episode/receipt.json $(BUDGET_RUN)/episode-score.json
	cmp $(BUDGET_REFERENCE)/episode-score.json $(BUDGET_RUN)/episode-score.json

RECODE_RUN = build/recode
RECODE_REFERENCE = docs/recode

.PHONY: recode-simulation
recode-simulation: | build
	$(PYTHON) -m tools.recode_simulation initial $(RECODE_RUN)/initial
	$(PYTHON) -m tools.recode_simulation replication $(RECODE_RUN)/replication
	$(PYTHON) -m tools.recode_score $(RECODE_RUN) $(RECODE_REFERENCE) $(RECODE_RUN)/score.json
	cmp $(RECODE_REFERENCE)/score.json $(RECODE_RUN)/score.json

RECODE_EPISODES_RUN = build/recode-episodes
RECODE_EPISODES_REFERENCE = docs/recode-episodes

.PHONY: recode-episodes
recode-episodes: | build
	$(PYTHON) -m tools.recode_episodes predict initial $(RECODE_EPISODES_RUN)/initial
	$(PYTHON) -m tools.recode_episodes predict replication $(RECODE_EPISODES_RUN)/replication
	$(PYTHON) -m tools.recode_episode_score $(RECODE_EPISODES_RUN) $(RECODE_EPISODES_REFERENCE) $(RECODE_EPISODES_RUN)/score.json
	cmp $(RECODE_EPISODES_REFERENCE)/score.json $(RECODE_EPISODES_RUN)/score.json

PROBE_RUN = build/probe-episodes
PROBE_REFERENCE = docs/probe-episodes

.PHONY: probe-episodes
probe-episodes: | build
	$(PYTHON) -m tools.probe_episodes predict initial $(PROBE_RUN)/initial
	$(PYTHON) -m tools.probe_episodes predict replication $(PROBE_RUN)/replication
	$(PYTHON) -m tools.probe_score $(PROBE_RUN) $(PROBE_REFERENCE) $(PROBE_RUN)/score.json
	cmp $(PROBE_REFERENCE)/score.json $(PROBE_RUN)/score.json

SCREEN_RUN = build/screen-probe
SCREEN_REFERENCE = docs/screen-probe

.PHONY: screen-probe
screen-probe: | build
	$(PYTHON) -m tools.screen_episodes predict initial $(SCREEN_RUN)/initial
	$(PYTHON) -m tools.screen_episodes predict replication $(SCREEN_RUN)/replication
	$(PYTHON) -m tools.screen_score $(SCREEN_RUN) $(SCREEN_REFERENCE) $(SCREEN_RUN)/score.json
	cmp $(SCREEN_REFERENCE)/score.json $(SCREEN_RUN)/score.json

CODEBOOK_RUN = build/codebook
CODEBOOK_REF = docs/codebook

.PHONY: codebook codebook-initial codebook-replication
codebook-initial: | build
	$(PYTHON) -m tools.codebook_episodes predict initial $(CODEBOOK_RUN)/initial

codebook-replication: | build
	$(PYTHON) -m tools.codebook_episodes predict replication $(CODEBOOK_RUN)/replication

codebook: codebook-initial codebook-replication
	$(PYTHON) -m tools.codebook_score $(CODEBOOK_RUN) $(CODEBOOK_REF) $(CODEBOOK_RUN)/score.json
	cmp $(CODEBOOK_REF)/score.json $(CODEBOOK_RUN)/score.json

TABLETOP_RUN = build/tabletop-retrieval
TABLETOP_REF = docs/tabletop-retrieval

PHOTO_RUN = build/photo-tabletop
PHOTO_REF = docs/photo-tabletop
PHOTO_CACHE ?= build/photo-intake

CUP_REF = docs/cup-locator
CUP_RUN = build/cup-locator

ANNOTATED_REF = docs/annotated-handoff
ANNOTATED_RUN = build/annotated-handoff

EXTRA_REF = docs/extra-send
EXTRA_RUN = build/extra-send

.PHONY: extra-send extra-send-initial extra-send-replication extra-send-score
extra-send-initial extra-send-replication: extra-send-%: | build
	$(PYTHON) -m tools.extra_send $* $(EXTRA_RUN)/$*

extra-send: extra-send-initial extra-send-replication
	$(PYTHON) -m tools.extra_send_score $(EXTRA_RUN) $(EXTRA_REF) $(EXTRA_RUN)/score.json
	cmp $(EXTRA_REF)/score.json $(EXTRA_RUN)/score.json

extra-send-score: | build
	$(PYTHON) -m tools.extra_send_score $(EXTRA_REF) $(EXTRA_REF) $(EXTRA_RUN)/score.json
	cmp $(EXTRA_REF)/score.json $(EXTRA_RUN)/score.json

.PHONY: annotated-handoff annotated-handoff-initial annotated-handoff-replication annotated-handoff-score
annotated-handoff-initial annotated-handoff-replication: annotated-handoff-%: | build
	$(PYTHON) -m tools.annotated_handoff predict $* $(ANNOTATED_RUN)/$*

annotated-handoff: annotated-handoff-initial annotated-handoff-replication
	$(PYTHON) -m tools.annotated_handoff_score $(ANNOTATED_RUN) $(ANNOTATED_REF) $(ANNOTATED_RUN)/score.json
	cmp $(ANNOTATED_REF)/score.json $(ANNOTATED_RUN)/score.json

annotated-handoff-score: | build
	$(PYTHON) -m tools.annotated_handoff_score $(ANNOTATED_REF) $(ANNOTATED_REF) $(ANNOTATED_RUN)/score.json
	cmp $(ANNOTATED_REF)/score.json $(ANNOTATED_RUN)/score.json

.PHONY: annotated-handoff-unknowns
annotated-handoff-unknowns: | build
	$(PYTHON) -m tools.annotated_unknowns $(ANNOTATED_REF) $(ANNOTATED_RUN)/unknowns.json
	cmp $(ANNOTATED_REF)/unknowns.json $(ANNOTATED_RUN)/unknowns.json

.PHONY: cup-locator cup-locator-initial cup-locator-replication cup-locator-score
cup-locator-initial cup-locator-replication: cup-locator-%: | build
	$(PYTHON) -m tools.cup_locator_trial predict $* $(PHOTO_CACHE) $(CUP_REF) $(CUP_RUN)/$*

cup-locator: cup-locator-initial cup-locator-replication
	$(PYTHON) -m tools.cup_locator_score $(CUP_RUN) $(CUP_REF) $(CUP_RUN)/score.json
	cmp $(CUP_REF)/score.json $(CUP_RUN)/score.json

cup-locator-score: | build
	$(PYTHON) -m tools.cup_locator_score $(CUP_REF) $(CUP_REF) $(CUP_RUN)/score.json
	cmp $(CUP_REF)/score.json $(CUP_RUN)/score.json

.PHONY: photo-tabletop photo-tabletop-initial photo-tabletop-replication
photo-tabletop-initial photo-tabletop-replication: photo-tabletop-%: | build
	$(PYTHON) -m tools.photo_tabletop predict $* $(PHOTO_CACHE) $(PHOTO_REF) $(PHOTO_RUN)/$*

photo-tabletop: photo-tabletop-initial photo-tabletop-replication
	$(PYTHON) -m tools.photo_tabletop_score $(PHOTO_RUN) $(PHOTO_REF) $(PHOTO_RUN)/score.json
	cmp $(PHOTO_REF)/score.json $(PHOTO_RUN)/score.json

.PHONY: tabletop-retrieval tabletop-retrieval-initial tabletop-retrieval-replication
tabletop-retrieval-initial tabletop-retrieval-replication: tabletop-retrieval-%: | build
	$(PYTHON) -m tools.tabletop_retrieval predict $* $(TABLETOP_RUN)/$*

tabletop-retrieval: tabletop-retrieval-initial tabletop-retrieval-replication
	$(PYTHON) -m tools.tabletop_score $(TABLETOP_RUN) $(TABLETOP_REF) $(TABLETOP_RUN)/score.json
	cmp $(TABLETOP_REF)/score.json $(TABLETOP_RUN)/score.json

JOINT_RUN = build/joint-handoff
JOINT_REF = docs/joint-handoff

.PHONY: joint-handoff joint-handoff-initial joint-handoff-replication
joint-handoff-initial joint-handoff-replication: joint-handoff-%: | build
	$(PYTHON) -m tools.joint_handoff predict $* $(JOINT_RUN)/$*

joint-handoff: joint-handoff-initial joint-handoff-replication
	$(PYTHON) -m tools.joint_score $(JOINT_RUN) $(JOINT_REF) $(JOINT_RUN)/score.json
	cmp $(JOINT_REF)/score.json $(JOINT_RUN)/score.json

EVENT_AFFECT_RUN = build/event-affect-binding
EVENT_AFFECT_REF = docs/event-affect-binding

.PHONY: event-affect-binding event-affect-binding-initial event-affect-binding-replication
event-affect-binding-initial event-affect-binding-replication: event-affect-binding-%: | build
	$(PYTHON) -m tools.event_affect_experiment predict $* $(EVENT_AFFECT_RUN)/$*

event-affect-binding: event-affect-binding-initial event-affect-binding-replication
	$(PYTHON) -m tools.event_affect_score $(EVENT_AFFECT_RUN) $(EVENT_AFFECT_REF) $(EVENT_AFFECT_RUN)/score.json
	cmp $(EVENT_AFFECT_REF)/score.json $(EVENT_AFFECT_RUN)/score.json

OWNERSHIP_RUN = build/archive-ownership
OWNERSHIP_REF = docs/archive-ownership

.PHONY: archive-ownership archive-ownership-initial archive-ownership-replication
archive-ownership-initial archive-ownership-replication: archive-ownership-%: | build
	$(PYTHON) -m tools.archive_ownership predict $* $(OWNERSHIP_RUN)/$*

archive-ownership: archive-ownership-initial archive-ownership-replication
	$(PYTHON) -m tools.ownership_score $(OWNERSHIP_RUN) $(OWNERSHIP_REF) $(OWNERSHIP_RUN)/score.json
	cmp $(OWNERSHIP_REF)/score.json $(OWNERSHIP_RUN)/score.json

LOW_RETEST_RUN = build/low-confidence-retest
LOW_RETEST_REF = docs/low-confidence-retest
LOW_RETEST_PROFILE = docs/delivery-confidence/fit/profile.json docs/delivery-confidence/fit/receipt.json

.PHONY: low-confidence-retest low-confidence-retest-initial low-confidence-retest-replication
low-confidence-retest-initial low-confidence-retest-replication: low-confidence-retest-%: | build
	$(PYTHON) -m tools.low_confidence_retest predict $* $(LOW_RETEST_RUN)/$* $(LOW_RETEST_PROFILE)

low-confidence-retest: low-confidence-retest-initial low-confidence-retest-replication
	$(PYTHON) -m tools.low_confidence_score $(LOW_RETEST_RUN) $(LOW_RETEST_REF) $(LOW_RETEST_PROFILE) $(LOW_RETEST_RUN)/score.json
	cmp $(LOW_RETEST_REF)/score.json $(LOW_RETEST_RUN)/score.json

CONFIDENCE_RUN = build/delivery-confidence
CONFIDENCE_REF = docs/delivery-confidence
CONFIDENCE_PROFILE = $(CONFIDENCE_RUN)/fit/profile.json $(CONFIDENCE_REF)/fit/receipt.json

.PHONY: delivery-confidence delivery-confidence-fit delivery-confidence-initial delivery-confidence-replication
delivery-confidence-fit: | build
	$(PYTHON) -m tools.confidence_experiment fit $(CONFIDENCE_RUN)/fit
	cmp $(CONFIDENCE_REF)/fit/profile.json $(CONFIDENCE_RUN)/fit/profile.json

delivery-confidence-initial delivery-confidence-replication: delivery-confidence-%: delivery-confidence-fit
	$(PYTHON) -m tools.confidence_experiment predict $* $(CONFIDENCE_RUN)/$* $(CONFIDENCE_PROFILE)

delivery-confidence: delivery-confidence-initial delivery-confidence-replication
	$(PYTHON) -m tools.confidence_score $(CONFIDENCE_RUN) $(CONFIDENCE_REF) $(CONFIDENCE_PROFILE) $(CONFIDENCE_RUN)/score.json
	cmp $(CONFIDENCE_REF)/score.json $(CONFIDENCE_RUN)/score.json

GAP_RUN = build/single-gap
GAP_REF = docs/single-gap

.PHONY: single-gap single-gap-initial single-gap-replication
single-gap-initial single-gap-replication: single-gap-%: | build
	$(PYTHON) -m tools.single_gap_experiment predict $* $(GAP_RUN)/$*

single-gap: single-gap-initial single-gap-replication
	$(PYTHON) -m tools.single_gap_score $(GAP_RUN) $(GAP_REF) $(GAP_RUN)/score.json
	cmp $(GAP_REF)/score.json $(GAP_RUN)/score.json

OFFSET_RUN = build/receiver-offset
OFFSET_REF = docs/receiver-offset
OFFSET_PROFILE = $(OFFSET_RUN)/fit/profile.json $(OFFSET_REF)/fit/receipt.json

.PHONY: receiver-offset receiver-offset-fit receiver-offset-initial receiver-offset-replication
receiver-offset-fit: | build
	$(PYTHON) -m tools.offset_experiment fit $(OFFSET_RUN)/fit
	cmp $(OFFSET_REF)/fit/profile.json $(OFFSET_RUN)/fit/profile.json

receiver-offset-initial: receiver-offset-fit
	$(PYTHON) -m tools.offset_experiment predict initial $(OFFSET_RUN)/initial $(OFFSET_PROFILE)

receiver-offset-replication: receiver-offset-fit
	$(PYTHON) -m tools.offset_experiment predict replication $(OFFSET_RUN)/replication $(OFFSET_PROFILE)

receiver-offset: receiver-offset-initial receiver-offset-replication
	$(PYTHON) -m tools.offset_score $(OFFSET_RUN) $(OFFSET_REF) $(OFFSET_PROFILE) $(OFFSET_RUN)/score.json
	cmp $(OFFSET_REF)/score.json $(OFFSET_RUN)/score.json

.PHONY: paired-packet-demo
paired-packet-demo: | build
	$(PYTHON) -m tools.paired_packet_demo $(PAIRED_DEMO)

.PHONY: active-packet-demo
PACKET_DEMO = build/active-packet-demo
active-packet-demo: | build
	$(PYTHON) -m engram.packet_bank fixture $(PACKET_DEMO)/input
	$(PYTHON) -m engram.packet_bank write $(PACKET_DEMO)/input/waveform.exo $(PACKET_DEMO)/input/packets.asend.jsonl $(PACKET_DEMO)/archive.nor
	$(PYTHON) -m engram.packet_bank read $(PACKET_DEMO)/archive.nor $(PACKET_DEMO)/readback
	cmp $(PACKET_DEMO)/input/waveform.exo $(PACKET_DEMO)/readback/waveform.exo
	cmp $(PACKET_DEMO)/input/packets.asend.jsonl $(PACKET_DEMO)/readback/packets.asend.jsonl
	cmp $(PACKET_DEMO)/input/archive.manifest.json $(PACKET_DEMO)/readback/archive.manifest.json

ITEM_PROBE_BENCH = build/paired-item-probe
.PHONY: paired-item-probe paired-item-probe-score
paired-item-probe: | build
	$(PYTHON) -m tools.paired_item_probe original $(ITEM_PROBE_BENCH)
	$(PYTHON) -m tools.paired_item_probe probe $(ITEM_PROBE_BENCH)

paired-item-probe-score:
	$(PYTHON) -m tools.paired_item_probe score $(ITEM_PROBE_BENCH)

TWO_PROBE_BENCH = build/paired-two-probes
.PHONY: paired-two-probes
paired-two-probes: | build
	$(PYTHON) -m tools.paired_two_probes original $(TWO_PROBE_BENCH)
	$(PYTHON) -m tools.paired_two_probes paired $(TWO_PROBE_BENCH)
	$(PYTHON) -m tools.paired_two_probes score $(TWO_PROBE_BENCH)
	cmp $(TWO_PROBE_BENCH)/score.json docs/paired-two-probes/score.json

TRANSIENT_BENCH = build/paired-transient-bias
.PHONY: transient-bias-original transient-bias-probes transient-bias-score
transient-bias-original: | build
	$(PYTHON) -m tools.paired_transient_bias original $(TRANSIENT_BENCH)

transient-bias-probes:
	$(PYTHON) -m tools.paired_transient_bias paired $(TRANSIENT_BENCH)

transient-bias-score:
	$(PYTHON) -m tools.paired_transient_bias score $(TRANSIENT_BENCH)
