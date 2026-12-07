"""A deterministic game character and two ways to record its simulated history."""
import json
from dataclasses import asdict, dataclass
from itertools import product

from tools.location_drift import SHORT_START, capture, drop_slots
from tools.location_model import PERIOD
from tools.wave_archive import nor_roundtrip


SITUATIONS = tuple(product((0, 1), range(-2, 5)))  # (pressure, risk)
FORMATS = ("journal", "journal_trust", "complete")
COMMON_EVENTS = ("entered_village", "found_map", "met_teammate")


def encode(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode("ascii")


@dataclass(frozen=True)
class Character:
    journal: tuple
    trust: int
    mood: int

    def remember(self, event, change, mood):
        return Character(self.journal + (event,), self.trust + change, mood)

    def choices(self):
        return tuple(self.trust + pressure * self.mood >= risk for pressure, risk in SITUATIONS)

    def save(self, kind):
        data = {"journal": self.journal}
        if kind not in FORMATS:
            raise ValueError("Unknown game save format")
        if kind in ("journal_trust", "complete"):
            data["trust"] = self.trust
        if kind == "complete":
            data["mood"] = self.mood
        return encode(data)

    @classmethod
    def load(cls, data):
        state = json.loads(data)
        return cls(tuple(state["journal"]), state.get("trust", 0), state.get("mood", 0))


def before_save(initial_trust, rescued):
    player = Character(COMMON_EVENTS, initial_trust, 0)
    if rescued:
        return player.remember("teammate_returned_during_alarm", 2, 1)
    return player.remember("teammate_absent_during_alarm", 0, player.mood)


def choice_matches(first, second):
    return sum(a == b for a, b in zip(first.choices(), second.choices()))


def compare_saves():
    results = []
    for trust, rescued in product((-1, 1), (False, True)):
        source = before_save(trust, rescued)
        for kind in FORMATS:
            restored = Character.load(nor_roundtrip(source.save(kind)))
            results.append(dict(initial_trust=trust, rescued=rescued, save=kind,
                                journal_exact=source.journal == restored.journal,
                                trust_exact=source.trust == restored.trust,
                                mood_exact=source.mood == restored.mood,
                                matched_choices=choice_matches(source, restored)))
    totals = {}
    for kind in FORMATS:
        cases = [case for case in results if case["save"] == kind]
        totals[kind] = {key: sum(case[key] for case in cases) for key in
                        ("journal_exact", "trust_exact", "mood_exact", "matched_choices")}
    return dict(situations=len(SITUATIONS), histories=4, totals=totals, cases=results)


def forks():
    # The save was made after a rescue, with initially cautious trust.
    source = before_save(-1, True)
    data = nor_roundtrip(source.save("complete"))
    left, right = Character.load(data), Character.load(data)
    initial = [choice_matches(source, branch) for branch in (left, right)]
    left = left.remember("teammate_kept_promise", 2, 1)
    right = right.remember("teammate_broke_promise", -2, -1)
    return dict(each_matched_source_before_new_event=initial,
                common_journal_preserved=left.journal[:-1] == right.journal[:-1] == source.journal,
                different_choices_after_events=len(SITUATIONS) - choice_matches(left, right),
                after_events=[asdict(left), asdict(right)])


def receive_trace(blob):
    """Count certain and possible overlap using three anonymously named same-clock channels."""
    a, first, second = json.loads(blob)
    if len({len(a), len(first), len(second)}) != 1 or not a or set(a) - set("01"):
        raise ValueError("Expected a complete reference and two equal-length observations")
    if (set(first) | set(second)) - set("01?"):
        raise ValueError("Invalid observation")
    lower = upper = 0
    for alarm, x, y in zip(a, first, second):
        if x != "?" and y != "?" and x != y:
            raise ValueError("Contradictory observations at a common tick")
        teammate = y if x == "?" else x
        if alarm == "1":
            lower += teammate == "1"
            upper += teammate != "0"
    return [lower, upper]


def compare_recorders():
    results = []
    files = {}
    for model in ("complement", "one_joint_cycle"):
        _, a, b, true_ticks = capture("shared", model)
        first = drop_slots(b, range(SHORT_START, SHORT_START + PERIOD))
        for method, second in (
            ("duplicate", first),
            ("separate_gap", drop_slots(b, range(12000, 12000 + PERIOD))),
            ("shared_gap", drop_slots(b, range(SHORT_START, SHORT_START + PERIOD))),
        ):
            data = nor_roundtrip(encode([a, first, second]))
            bounds = receive_trace(data)
            if not bounds[0] <= true_ticks <= bounds[1]:
                raise AssertionError("Bounds contradicted the unmasked source trace")
            files[model, method] = data
            recovered_event = None
            if bounds[0] > 0:
                recovered_event = "teammate_returned_during_alarm"
            elif bounds[1] == 0:
                recovered_event = "teammate_absent_during_alarm"
            results.append(dict(history=model, method=method, true_overlap_ms=true_ticks,
                                bounds_ms=bounds, recovered_event=recovered_event, bytes=len(data)))
    size, = {len(data) for data in files.values()}
    same_files = {method: data == files["one_joint_cycle", method]
                  for (model, method), data in files.items() if model == "complement"}
    return dict(bytes_per_handoff=size, identical_across_histories=same_files, cases=results)


def run():
    journal_collision = []
    for rescued in (False, True):
        left, right = [before_save(trust, rescued) for trust in (-1, 1)]
        journal_collision.append(dict(rescued=rescued,
                                     identical_save=left.save("journal") == right.save("journal"),
                                     differing_choices=len(SITUATIONS) - choice_matches(left, right)))
    return dict(source="deterministic_game", people=0, saves=compare_saves(),
                same_journal=journal_collision, branches=forks(), recordings=compare_recorders())


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
