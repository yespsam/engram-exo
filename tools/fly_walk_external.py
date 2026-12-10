"""Print the registered model-only predictions for one independent fly-walk batch."""
import argparse
from hashlib import sha256
import json
import random

from tools.odor_memory import Memory
from tools.odor_walk import STEPS, train_pair, walk_sides
from tools.odor_walk_bouts import HIGH, segments, summarize
from tools.wave_archive import program_nor, read_nor


SEEDS = {"initial": 97427, "replication": 97527}


def predict(batch):
    rng = random.Random(SEEDS[batch])
    tracks = []
    for pair in range(32):
        train_a_side = -1 if pair % 2 == 0 else 1
        memories, _ = train_pair(rng, train_a_side)
        walk_seed = rng.getrandbits(64)
        for target, memory in enumerate(memories):
            payload = memory.save("weights_only")
            bank = program_nor(payload)
            restored = read_nor(bank)
            if restored != payload:
                raise ValueError("Learned weights changed during readback")
            sides = list(walk_sides(Memory.load(restored), -train_a_side, walk_seed))
            if len(sides) != STEPS:
                raise ValueError("Incomplete simulated minute")
            high_sides = sides if target == 0 else [HIGH - side for side in sides]
            tracks.append(dict(pair=pair, high_odor="AB"[target], walk_seed=str(walk_seed),
                               bank_sha256=sha256(bank).hexdigest(), runs=segments(high_sides)))
    return dict(batch=batch, seed=SEEDS[batch], track_source="synthetic",
                summary=summarize(tracks), tracks=tracks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", choices=SEEDS)
    print(json.dumps(predict(parser.parse_args().batch), sort_keys=True,
                     allow_nan=False, separators=(",", ":")))
