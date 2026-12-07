import unittest

from tools.bodily_self import CONDITIONS, read_conditions, summarize


class BodilySelfTests(unittest.TestCase):
    def test_pair_by_participant_and_by_table_two_item(self):
        rows = [("Participant / Condition", "S1", "S2", "S3", "S4")]
        for condition in CONDITIONS:
            rows.append((condition, None, None, None, None))
            synchronous = condition.startswith("SS")
            ids = range(1, 31) if synchronous else range(30, 0, -1)
            for person in ids:
                ownership = 2 if person <= 15 else -2
                location = int(synchronous and person == 30)
                rows.append((person, location, -ownership, 3, ownership))
            rows.append(("Mean", 0, 0, 0, 0))
        result = summarize(read_conditions(iter(rows)))
        primary = result["conditions"][CONDITIONS[0]]
        self.assertEqual(primary["positive"], dict(both=0, ownership_only=15, location_only=1, neither=14))
        self.assertEqual(primary["positive_ownership_with_neutral_location"], 15)
        differences = result["synchronous_compared_to_asynchronous"]["1PP-1PP"]
        self.assertEqual(differences["ownership"]["equal"], 30)
        self.assertEqual(differences["location"], dict(higher=1, equal=29, lower=0))
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            read_conditions(iter(rows[:-2]))
