"""Exercise the location-probe scoring rules with explicitly synthetic reports."""
import json

from tools.location_probe import MAX_DELAY, MIN_DELAY, SCHEMA, score


def fixture(answers, sampled_first=True, first="A"):
    """Six responses in presentation order; 'view' means follow the displayed camera."""
    if len(answers) != 6:
        raise ValueError("Provide six synthetic responses")
    rows = iter(answers)
    blocks = []
    now = 100
    for probed in (sampled_first, not sampled_first):
        phases = []
        for i in range(8):
            view = first if i%2 == 0 else ("B" if first == "A" else "A")
            probe = None
            if probed and i not in (1, 4):
                delay = 5000 + i*900
                shown = now+delay+10
                key = next(rows)
                if key == "view":
                    key = view
                elif key == "opposite":
                    key = "B" if view == "A" else "A"
                response_time = None if key is None else shown+450
                probe = dict(delay_ms=delay, shown_ms=shown, answer=key, answer_ms=response_time,
                             closed_ms=shown+5000 if key is None else response_time)
            phases.append(dict(view=view, start_ms=now, end_ms=now+20000, max_gap_ms=17, probe=probe))
            now += 20000
        blocks.append(dict(probed=probed, phases=phases, recall="simultaneous", recall_ms=now+800))
        now += 5000
    return dict(schema=SCHEMA, session="software-check", source="synthetic", status="complete",
                reason=None, blocks=blocks)


def check():
    scenarios = {"follows_view":["view"]*6, "both_at_every_probe":["both"]*6,
                 "mixed":["other", None, "unsure", "opposite", "both", "view"], "all_missed":[None]*6}
    results = {}
    for name, answers in scenarios.items():
        record = score(fixture(answers))
        results[name] = dict(by_view=record["sampled"]["by_view"], sampled_recall=record["sampled"]["recall"],
                             unprobed_recall=record["probe_free"]["recall"])
    # Ideal scheduling with no frame delay; a 1 s episode on every hold at [9 s, 10 s).
    possible_delays = range(MIN_DELAY, MAX_DELAY + 1)
    one_hit = sum(9000 <= delay < 10000 for delay in possible_delays) / len(possible_delays)
    sensitivity = dict(eligible_delays=len(possible_delays), probes=6,
                       any_hit_if_episode_at_9_to_10_s=1-(1-one_hit)**6,
                       any_hit_if_episode_at_0_to_1_s=0.0)
    return dict(source="synthetic", people=0, planned_probes_per_sampled_block=6,
                scenarios=results, ideal_schedule_sensitivity=sensitivity)


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
