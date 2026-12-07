"""Simulate field-by-field handoff and whole-character snapshot restore; score anonymously."""
import json
import subprocess
import sys
from collections import Counter
from itertools import combinations, permutations, product

from tools.game_save import Character, SITUATIONS, before_save, encode
from tools.wave_archive import nor_roundtrip


FIELDS = ("journal", "trust", "mood")
EVENTS = {2: ("teammate_kept_promise", 2, 1), 4: ("teammate_broke_promise", -2, -1)}
VIEWS = {"endpoints": (0, 6), "halfway": (0, 3, 6), "all_ticks": tuple(range(7))}
MODES = ("gradual", "restart")


class Carriers:
    def __init__(self, character):
        self.old = {field: getattr(character, field) for field in FIELDS}
        self.new = {}

    def character(self):
        if self.old.keys() & self.new.keys() or (self.old.keys() | self.new.keys()) != set(FIELDS):
            raise ValueError("Each field must have exactly one live owner")
        return Character(**self.old, **self.new)

    def move_field(self, field):
        self.new[field] = self.old.pop(field)

    def restart(self):
        snapshot = self.character().save("complete")
        self.old.clear()
        restored = Character.load(nor_roundtrip(snapshot))
        self.new = {field: getattr(restored, field) for field in FIELDS}

    def apply(self, event):
        updated = self.character().remember(*event)
        for store in (self.old, self.new):
            for field in store:
                store[field] = getattr(updated, field)

    @staticmethod
    def probe(accessible):
        # With the other carrier disconnected, count only values actually returned.
        missing = object()
        replies = [accessible.get(field, missing) for field in FIELDS]
        return sum(reply is not missing for reply in replies)


def simulate(initial, steps, order, mode):
    carriers = Carriers(initial)
    reference = initial
    behavior, probes = [], []
    for tick in range(7):
        if mode == "gradual" and tick in steps:
            carriers.move_field(order[steps.index(tick)])
        elif mode == "restart" and tick == steps[1]:
            carriers.restart()
        if tick in EVENTS:
            carriers.apply(EVENTS[tick])
            reference = reference.remember(*EVENTS[tick])
        visible = carriers.character()
        if visible != reference or visible.choices() != reference.choices():
            raise AssertionError("State or choices diverged from the uninterrupted reference")
        behavior.append((tick, visible.journal, visible.choices()))
        probes.append([tick, carriers.probe(carriers.old), carriers.probe(carriers.new)])
    if carriers.old or set(carriers.new) != set(FIELDS):
        raise AssertionError("Incomplete handoff")
    views = {name: encode({"probes": [probes[i] for i in ticks]}) for name, ticks in VIEWS.items()}
    views["behavior"] = encode({"behavior": behavior})
    return views, visible.save("complete")


def score_anonymously(keys):
    # Sorting unique byte strings removes trial order, pair membership and repeat counts.
    unique = sorted(set(keys))
    request = b"[" + b",".join(unique) + b"]"
    reply = subprocess.run([sys.executable, "-m", "tools.game_handoff_reader"],
                           input=request, capture_output=True, check=True)
    answers = json.loads(reply.stdout)
    if len(answers) != len(unique):
        raise ValueError("Incomplete blind result")
    return dict(zip(unique, answers))


def run():
    trials = []
    for trust, rescued in product((-1, 1), (False, True)):
        initial = before_save(trust, rescued)
        for steps in combinations(range(1, 7), 3):
            for order in permutations(FIELDS):
                gradual, save_g = simulate(initial, steps, order, "gradual")
                restart, save_r = simulate(initial, steps, order, "restart")
                if gradual["behavior"] != restart["behavior"] or save_g != save_r:
                    raise AssertionError("Pair differs in publicly visible behavior or final save")
                # Give the restored character an archived record from its paired gradual run.
                assigned = nor_roundtrip(gradual["all_ticks"])
                trials.append((steps, gradual, restart, assigned))

    keys = {blob for _, gradual, restart, assigned in trials
            for blob in (*gradual.values(), *restart.values(), assigned)}
    answers = score_anonymously(keys)
    counts = {view: {mode: Counter() for mode in MODES} for view in ("behavior", *VIEWS)}
    archive, direct = Counter(), Counter()
    for _, gradual, restart, assigned in trials:
        for mode, files in zip(MODES, (gradual, restart)):
            for view, blob in files.items():
                counts[view][mode][answers[blob]] += 1
        archive[answers[assigned]] += 1
        direct[answers[restart["all_ticks"]]] += 1
    steps, gradual, restart, _ = trials[0]
    witness = {mode: json.loads(files["all_ticks"])["probes"]
               for mode, files in zip(MODES, (gradual, restart))}
    return dict(source="game_simulation", people=0, histories=4, tick_triples=20, field_orders=6,
                pairs=len(trials), choices_per_tick=len(SITUATIONS), observed_ticks=7,
                pairs_identical_behavior_and_final_save=len(trials),
                unique_blind_inputs=len(keys), verdicts_by_view_and_actual_mode=counts,
                restored_copy=dict(presented_gradual_archive=archive, measured_in_own_run=direct),
                example=dict(gradual_transfer_ticks=steps, counts_old_then_new=witness))


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
