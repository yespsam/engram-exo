from array import array
from copy import deepcopy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from source_memory import pipeline as p
from source_memory.fixture import demo, synthetic_session


def data(phase):
    rec, manifest, edges, key = synthetic_session(phase)
    return p.make_epochs(rec, manifest, io.StringIO(edges)), key


class SourceMemoryTests(unittest.TestCase):
    def test_predictions_unchanged_by_swapped_held_out_truth(self):
        train, train_key = data("calibration")
        test, key = data("evaluation")
        model = p.fit(train, train_key)
        blind = p.predict(model, test)
        initial = p.score(blind, key)
        for row in key["trials"]:
            row["room"] = {"A":"B", "B":"A"}[row["room"]]
        self.assertEqual(blind, p.predict(model, test))
        self.assertEqual(initial["balanced_accuracy_on_covered"], 1)
        self.assertEqual(p.score(blind, key)["balanced_accuracy_on_covered"], 0)

    def test_only_id_and_eeg_are_allowed_per_epoch(self):
        train, train_key = data("calibration")
        model = p.fit(train, train_key)
        for field in ("word", "room", "choice", "choices_sample", "buttonOrder"):
            test, _ = data("evaluation")
            test["epochs"][0][field] = "A"
            with self.subTest(field=field), self.assertRaises(ValueError):
                p.predict(model, test)

    def test_held_out_session_and_provenance(self):
        train, train_key = data("calibration")
        model = p.fit(train, train_key)
        for field, value in [("session",train["session"]), ("pair","01010101"),
                             ("origin","recorded"), ("phase","calibration")]:
            test, _ = data("evaluation")
            test[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                p.predict(model, test)
        test, test_key = data("evaluation")
        with self.assertRaises(ValueError):
            p.fit(test, test_key)
        model["rate"] = 256
        with self.assertRaises(ValueError):
            p.predict(model, test)

    def test_epoch_ends_before_options_and_ignores_later_activity(self):
        rec, mf, edges, _ = synthetic_session("evaluation")
        expected = p.make_epochs(rec, mf, io.StringIO(edges))
        for line in edges.splitlines()[1:]:
            _, _, choice = line.split(",")
            i = int(choice)
            rec.samples[i:i+10] = array("f", [9999])*10
        actual = p.make_epochs(rec, mf, io.StringIO(edges))
        self.assertEqual(actual, expected)

    def test_missing_pulse_short_gate_or_wrong_session_is_rejected(self):
        rec, mf, edges, _ = synthetic_session("evaluation")
        header, line, *rest = edges.splitlines()
        s, cue, gate = line.split(",")
        for alternative in ([], [f"{s},{cue},{int(cue)+2}"], [f"deaddeaddeaddead,{cue},{gate}"], [line, line]):
            blob = "\n".join([header, *alternative, *rest])
            with self.assertRaises(ValueError):
                p.make_epochs(rec, mf, io.StringIO(blob))
        rec.events.append((0,1))
        with self.assertRaises(ValueError):
            p.make_epochs(rec, mf, io.StringIO(edges))

    def test_artifact_and_tie_produce_abstentions(self):
        train, tk = data("calibration")
        test, key = data("evaluation")
        model = p.fit(train, tk)
        test["epochs"][0]["uv"][0] = 800
        partial = p.score(p.predict(model, test), key)
        self.assertEqual(partial["coverage"], 15/16)
        model["centers"]["B"] = model["centers"]["A"]
        result = p.score(p.predict(model, test), key)
        self.assertEqual(result["coverage"], 0)
        self.assertIsNone(result["balanced_accuracy_on_covered"])

    def test_wrong_or_duplicate_score_ids_rejected(self):
        train, tk = data("calibration")
        test, key = data("evaluation")
        guesses = p.predict(p.fit(train, tk), test)
        for new in (key["trials"][1]["id"], "0"*16):
            broken = deepcopy(key)
            broken["trials"][0]["id"] = new
            with self.assertRaises(ValueError):
                p.score(guesses, broken)

    def test_blind_cli_runs_with_only_model_and_epochs(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            demo(base)
            (base/"evaluation-key.json").unlink()
            out = base/"blind.json"
            result = subprocess.run([sys.executable, "-m", "source_memory", "predict",
                                     base/"model.json", base/"evaluation-epochs.json", out],
                                    capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(out.read_text()), json.loads((base/"predictions.json").read_text()))

    def test_single_clock_ingest_and_replay_match_fixture(self):
        from source_memory.acquisition import bundle
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            demo(root)
            manifest = json.loads((root/"evaluation-manifest.json").read_text())
            content = (root/"evaluation-stream.csv").read_text()
            out = root/"capture"
            report = bundle(io.StringIO(content), manifest, 128, out)
            self.assertEqual(report["pulses"], 16)
            self.assertEqual((out/"record.exo").read_bytes(), (root/"evaluation.exo").read_bytes())
            self.assertEqual(json.loads((out/"epochs.json").read_text()),
                             json.loads((root/"evaluation-epochs.json").read_text()))
            with self.assertRaises(ValueError):
                bundle(io.StringIO(content), manifest, 128, out)
            for broken in (content.replace("0,","1,",1), content.replace(",1\n",",0\n")):
                with self.assertRaises(ValueError):
                    bundle(io.StringIO(broken), manifest, 128, root/"fault")
                self.assertFalse((root/"fault").exists())
