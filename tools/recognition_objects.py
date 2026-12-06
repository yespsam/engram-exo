"""Stimulus partition and crossed participant/item uncertainty for ds005189."""
from collections import defaultdict
from hashlib import sha256

import numpy as np


def target_catalog(trials):
    catalog = {row["obj"]: row["scene"] for _, row in trials}
    if len(catalog) != 100 or len(trials) != len(catalog):
        raise ValueError("Expected 100 distinct target objects per participant")
    return catalog


def partition(catalog):
    scenes = defaultdict(list)
    for name, scene in catalog.items():
        scenes[scene].append(name)
    if len(scenes) != 10 or any(len(names) != 10 for names in scenes.values()):
        raise ValueError("Expected ten scenes with ten targets each")

    def sort_key(name):
        text = "engram-exo/recognition-object-v1\n" + name
        return sha256(text.encode("utf-8")).hexdigest(), name

    training, held = [], []
    for scene in sorted(scenes):
        ranked = sorted(scenes[scene], key=sort_key)
        held.extend(ranked[:5])
        training.extend(ranked[5:])
    return training, held


def split(ids, objects, catalog):
    training, held = partition(catalog)
    if not set(objects).issubset(catalog):
        raise ValueError("Uncatalogued target object")
    dev = ids <= 20
    known = np.isin(objects, training)
    train, test = dev & known, ~dev & ~known
    train_ids, test_ids = np.unique(ids[train]), np.unique(ids[test])
    actual_train, actual_test = np.unique(objects[train]), np.unique(objects[test])
    if np.intersect1d(train_ids, test_ids).size or np.intersect1d(actual_train, actual_test).size:
        raise ValueError("Training and test identities overlap")
    counts = {"dev_people_held_objects": int((dev & ~known).sum()),
              "test_people_training_objects": int((~dev & known).sum())}
    info = dict(train_subjects=train_ids.tolist(), test_subjects=test_ids.tolist(),
                train_objects=actual_train.tolist(), test_objects=actual_test.tolist(),
                unused_trials=counts, catalog={scene: {
                    "train": [name for name in training if catalog[name] == scene],
                    "test": [name for name in held if catalog[name] == scene]}
                    for scene in sorted(set(catalog.values()))})
    return train, test, info


def crossed_weights(n_people, column, catalog, draws):
    """Sample people and stratified item counts using the fixed experiment seed."""
    rng = np.random.default_rng(519)
    person_weights = rng.multinomial(n_people, np.full(n_people, 1 / n_people), size=draws)
    item_weights = np.zeros((draws, len(column)), dtype=int)
    for scene in sorted({catalog[name] for name in column}):
        indices = [col for item, col in column.items() if catalog[item] == scene]
        n = len(indices)
        item_weights[:, indices] = rng.multinomial(n, np.full(n, 1 / n), size=draws)
    return person_weights, item_weights


def crossed_interval(y, predictions, ids, objects, catalog, test_objects, draws=10000,
                     *, baseline_predictions=None):
    """Bootstrap macro balanced accuracy, or its paired change versus a baseline."""
    trial_scores = (predictions == y).astype(int)
    if baseline_predictions is not None:
        if np.shape(baseline_predictions) != y.shape:
            raise ValueError("One baseline prediction is required per test trial")
        trial_scores -= (baseline_predictions == y).astype(int)
    people, rows = np.unique(ids, return_inverse=True)
    column = {item: i for i, item in enumerate(test_objects)}
    cols = np.array([column[item] for item in objects])
    if len(set(zip(rows, cols))) != len(y):
        raise ValueError("Repeated participant/object trial")
    person_weights, item_weights = crossed_weights(len(people), column, catalog, draws)

    balanced = np.zeros((draws, len(people)))
    valid = np.ones_like(balanced, dtype=bool)
    for cls in (0, 1):
        present = np.zeros((len(people), len(column)), dtype=int)
        hits = np.zeros_like(present)
        mask = y == cls
        present[rows[mask], cols[mask]] = 1
        hits[rows[mask], cols[mask]] = trial_scores[mask]
        denominators = item_weights @ present.T
        numerators = item_weights @ hits.T
        have_class = denominators > 0
        valid &= have_class
        balanced += 0.5 * numerators / np.maximum(denominators, 1)
    valid_people = person_weights * valid
    n = valid_people.sum(axis=1)
    scores = ((balanced * valid_people).sum(axis=1)[n > 0] / n[n > 0])
    if not scores.size:
        raise ValueError("No evaluable bootstrap draws")
    return dict(percentile_95=np.quantile(scores, [.025, .975]).tolist(),
                draws=draws, usable_draws=len(scores),
                skipped_person_occurrences=int(person_weights[~valid].sum()))
