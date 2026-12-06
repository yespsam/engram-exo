"""Synthetic integration fixture with a deliberately injected class signal."""
from array import array
import csv
import io
import json
from pathlib import Path
import random

from engram.cartridge import Recording, atomic_write, decode, encode, program_image
from . import pipeline


def synthetic_session(phase):
    rng = random.Random(114 if phase == "calibration" else 115)
    ident = lambda: format(rng.getrandbits(64), "016x")
    session = ident()
    meta = dict(protocol=pipeline.PROTOCOL, session=session, pair="ba5eba11", phase=phase, origin="synthetic")
    rooms = ["A","B"] * (pipeline.TRIALS//2)
    rng.shuffle(rooms)
    rate = 128
    uv = array("f", (rng.gauss(0, 2) for _ in range((pipeline.TRIALS*3+2)*rate)))
    rows, ids = [], []
    edgefile = io.StringIO()
    writer = csv.writer(edgefile)
    writer.writerow(["session", "cue_sample", "choices_sample"])
    for index, room in enumerate(rooms):
        trial = ident()
        ids.append(trial)
        cue = (1 + 3*index)*rate
        writer.writerow([session, cue, cue+round(1.2*rate)])
        for t in range(cue+pipeline.offset(rate,400), cue+pipeline.offset(rate,600)):
            uv[t] += 7 if room == "A" else -7
        rows.append({"id":trial, "room":room, "choice":room if index else "unknown"})
    rec = Recording(0, "sm-" + session + ":Pz", rate, uv, [])
    return rec, {**meta, "trial_ids":ids}, edgefile.getvalue(), {**meta, "trials":rows}


def demo(directory):
    directory = Path(directory)
    def save(name, value):
        atomic_write(directory / name, (json.dumps(value, allow_nan=False)+"\n").encode())
    epochs, keys = {}, {}
    for phase in ("calibration", "evaluation"):
        record, manifest, edges, key = synthetic_session(phase)
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(["sample", "uv", "optical"])
        pulses = {int(r[k]): level for r in csv.DictReader(io.StringIO(edges))
                  for k, level in (("cue_sample", 1), ("choices_sample", 0))}
        level = 0
        for index, value in enumerate(record.samples):
            level = pulses.get(index, level)
            writer.writerow([index, value, level])
        atomic_write(directory / (phase+"-stream.csv"), stream.getvalue().encode())
        image = encode(record)
        atomic_write(directory / (phase+".exo"), image)
        atomic_write(directory / (phase+".nor"), program_image(image))
        atomic_write(directory / (phase+"-edges.csv"), edges.encode())
        epochs[phase] = pipeline.make_epochs(decode(image), manifest, io.StringIO(edges))
        keys[phase] = key
        save(phase+"-epochs.json", epochs[phase])
        save(phase+"-manifest.json", manifest)
        save(phase+"-key.json", key)
    model = pipeline.fit(epochs["calibration"], keys["calibration"])
    guesses = pipeline.predict(model, epochs["evaluation"])
    result = pipeline.score(guesses, keys["evaluation"])
    save("model.json", model)
    save("predictions.json", guesses)
    save("score.json", result)
    return result
