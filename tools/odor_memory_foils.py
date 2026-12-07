"""Compare association with recall corroborated by the recipient's own stored episodes."""
import json
import random
from collections import Counter
from itertools import combinations, permutations, product

from tools.continuity_fork import start_reader
from tools.odor_memory import CUES, N_CHANNELS, Memory, grade, trainer_worker
from tools.wave_archive import nor_roundtrip


def corroborated(memory, cue):
    observed = set(cue)
    if len(observed) != len(cue) or len(observed) not in (7, 8):
        return None
    slots = [slot for slot in memory.slots if observed.issubset(slot)]
    if len(slots) != 1:
        return None
    return memory.association(slots[0])


def foil_trials():
    trials = [("novel_E", CUES[4], None)]
    rng = random.Random(41027)
    seen = set(CUES)
    while len(seen) < len(CUES) + 32:
        cue = tuple(sorted(rng.sample(range(N_CHANNELS), 8)))
        if cue not in seen:
            seen.add(cue)
            trials.append(("other_novel", cue, None))
    for odor, cue in enumerate(CUES[:4]):
        trials.append(("old", cue, odor))
        replacement = min(set(range(N_CHANNELS)) - set(cue))
        for c in cue:
            masked = tuple(i for i in cue if i != c)
            lure = tuple(sorted((*masked, replacement)))
            alias = tuple(i for i in lure if i != replacement)
            if alias != masked:
                raise AssertionError("Expected exactly the same observed channels")
            trials.extend((("masked_old", masked, odor), ("near_novel", lure, None),
                           ("masked_near_novel", alias, None)))
    return trials


def foil_reader(channel, snapshot, writable):
    with channel:
        while True:
            action, payload = channel.recv()
            if action == "stop":
                return
            if action != "probe":
                raise ValueError("Expected a checkpoint and unlabeled probes")
            raw, patterns = payload
            memory = Memory.load(raw)
            channel.send([(memory.association(cue), corroborated(memory, cue)) for cue in patterns])


def run():
    histories = {}
    with start_reader(None, target=trainer_worker) as (train, _):
        for rewarded, order in product(combinations(range(4), 2), permutations(range(4))):
            events = [(CUES[i], 1 if i in rewarded else -1) for i in order]
            _, states = train("train", events)
            histories[rewarded, order] = states["complete"]
    trials = foil_trials()
    cues = sorted({cue for _, cue, _ in trials})
    scores = {}
    with start_reader(None, writable=False, target=foil_reader) as (probe, _):
        for (rewarded, _), state in histories.items():
            results = probe("probe", (nor_roundtrip(state), cues))
            if len(results) != len(cues):
                raise ValueError("Incomplete foil answers")
            answers = dict(zip(cues, results))
            for label, cue, odor in trials:
                want = None if odor is None else (1 if odor in rewarded else -1)
                bucket = scores.setdefault(label, {"association": Counter(), "corroborated": Counter()})
                for method, value in zip(("association", "corroborated"), answers[cue]):
                    bucket[method][grade(want, value)] += 1
    return dict(histories=len(histories), unique_queries_per_checkpoint=len(cues), scores=scores)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
