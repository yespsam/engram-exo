import itertools
import json
import unittest

from tools.game_handoff import Carriers, FIELDS, simulate
from tools.game_handoff_reader import classify
from tools.game_save import before_save


class GameHandoffTests(unittest.TestCase):
    def test_evolving_fields_follow_their_live_owner(self):
        source = before_save(-1, False)
        event = ("promise", 2, 1)
        system = Carriers(source)
        system.move_field("journal")
        system.apply(event)
        self.assertEqual(system.new, {"journal": source.journal + ("promise",)})
        self.assertEqual(system.old, {"trust": 1, "mood": 1})
        self.assertEqual(system.character(), source.remember(*event))
        self.assertEqual([system.probe(port) for port in (system.old, system.new)], [2, 1])

    def test_actual_paths_with_equal_behavior_and_final_bytes(self):
        source = before_save(1, True)
        gradual, g_save = simulate(source, (1, 2, 3), FIELDS, "gradual")
        restart, r_save = simulate(source, (1, 2, 3), FIELDS, "restart")
        self.assertEqual(g_save, r_save)
        self.assertEqual(gradual["behavior"], restart["behavior"])
        self.assertEqual(gradual["halfway"], restart["halfway"])
        self.assertEqual(classify(json.loads(gradual["halfway"])), "insufficient")
        self.assertEqual(classify(json.loads(gradual["all_ticks"])), "gradual")
        self.assertEqual(classify(json.loads(restart["all_ticks"])), "restart")

    def test_partial_observations_against_independent_rate_bound(self):
        # A gradual trace gains at most one field per tick. A restart is a single jump.
        paths = set(itertools.permutations([0, 0, 0, 1, 1, 1]))
        paths.update(itertools.permutations([0, 0, 0, 0, 0, 3]))
        for path in paths:
            levels = [0, *itertools.accumulate(path)]
            for mask in range(128):
                observed = {t: n for t, n in enumerate(levels) if mask & (1 << t)}
                anchored = sorted(({0: 0, 6: 3} | observed).items())
                gradual = all(n2 - n1 <= t2 - t1 for (t1, n1), (t2, n2)
                              in zip(anchored, anchored[1:]))
                abrupt = all(n in (0, 3) for n in observed.values())
                verdict = "insufficient" if gradual and abrupt else ("gradual" if gradual else "restart")
                rows = [[t, 3 - n, n] for t, n in observed.items()]
                self.assertEqual(classify({"probes": rows}), verdict)

    def test_rejects_leaked_labels_and_impossible_traces(self):
        for packet in ({"probes": [], "mode": "gradual"}, {"probes": [[2, 1, 1]]},
                       {"probes": [[2, 2, 1], [3, 0, 3]]}):
            with self.subTest(packet=packet), self.assertRaises(ValueError):
                classify(packet)
