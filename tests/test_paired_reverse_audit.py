import unittest

try:
    from tools.paired_reverse_audit import decisions
except ModuleNotFoundError as exc:
    if exc.name not in {"numpy", "scipy"}:
        raise
    decisions = None


@unittest.skipIf(decisions is None, "requires research dependencies")
class ReverseDecisionTests(unittest.TestCase):
    def test_checked_outcomes_and_unselected_packet(self):
        originals = [dict(trial_id=str(i), delivery_status="delivered", intent_label="left") for i in range(5)]
        audits = [dict(trial_id="c"+str(i), delivery_status=status, intent_label=label)
                  for i, (status, label) in enumerate((("delivered", "left"), ("delivered", "right"),
                                                        ("retry", "unknown"), ("unknown", "unknown")))]
        links = [dict(number=i+1, original_trial=str(i), audit_trial=p["trial_id"]) for i, p in enumerate(audits)]
        rows = decisions(originals, audits, links)
        self.assertEqual([r["reason"] for r in rows], ["same", "opposite", "retry", "unknown", "not_selected"])
        self.assertEqual([r["final_label"] for r in rows], ["left", "unknown", "unknown", "unknown", "left"])
        self.assertTrue(all(p["intent_label"] == "left" for p in originals))
        links[1]["audit_trial"] = links[0]["audit_trial"]
        with self.assertRaisesRegex(ValueError, "pairing"):
            decisions(originals, audits, links)
