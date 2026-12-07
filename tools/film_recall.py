"""Seal and decode predefined film-memory fMRI windows without recall annotations."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import shutil
import tempfile
from urllib.request import urlopen
from pathlib import Path

import numpy as np
from scipy import ndimage
from scipy.spatial.transform import Rotation

from engram.cartridge import atomic_write
from tools.wave_archive import program_nor, read_nor

PEOPLE = ("01", "02", "07", "09")
TR = 1.5
LAG = 3
WIDTH = 6
SOURCES = Path(__file__).with_name("film-recall-sources.json")


def fingerprint(path):
    check = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            check.update(block)
    return check.hexdigest()


def source(cache, name, sources=SOURCES):
    path = cache / name
    if fingerprint(path) != json.loads(sources.read_text())[name]["sha256"]:
        raise ValueError(f"Source fingerprint differs: {name}")
    return path


def fetch(cache, sources=SOURCES):
    cache.mkdir(parents=True, exist_ok=True)
    for name, spec in json.loads(sources.read_text()).items():
        path = cache / name
        if path.exists() and fingerprint(path) == spec["sha256"]:
            continue
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as temp:
            pending = Path(temp.name)
        try:
            with urlopen(spec["url"], timeout=120) as response, pending.open("wb") as out:
                shutil.copyfileobj(response, out, 1 << 20)
            if fingerprint(pending) != spec["sha256"]:
                raise ValueError(f"Download fingerprint differs: {name}")
            os.replace(pending, path)
        finally:
            pending.unlink(missing_ok=True)


def volumes(path):
    """Stream NIfTI volumes in stored voxel order, reducing before retaining a run."""
    from nibabel import Nifti1Header
    with gzip.open(path, "rb") as stream:
        header = Nifti1Header.from_fileobj(stream)
        shape = header.get_data_shape()
        if shape[:3] != (96, 96, 60) or not np.allclose(header.get_zooms(), (2, 2, 2, TR)):
            raise ValueError(f"Unexpected image grid in {path.name}")
        stream.seek(int(header["vox_offset"]))
        dtype = header.get_data_dtype()
        count = int(np.prod(shape[:3]))
        data = np.empty((shape[3], 24, 24, 15), dtype=np.float32)
        for t in range(len(data)):
            raw = np.frombuffer(stream.read(count * dtype.itemsize), dtype)
            volume = raw.reshape(shape[:3], order="F")
            data[t] = volume.reshape(24, 4, 24, 4, 15, 4).mean(axis=(1, 3, 5))
        slope, intercept = header.get_slope_inter()
        if slope is not None:
            data *= slope
            data += intercept
    return data, header.get_best_affine()


def mask_and_points(reference):
    mask = reference > .35 * np.percentile(reference, 95)
    groups, count = ndimage.label(mask)
    if not count:
        raise ValueError("No connected image foreground")
    largest = 1 + np.argmax(np.bincount(groups.ravel())[1:])
    mask = ndimage.binary_fill_holes(groups == largest)
    fit = np.argwhere(ndimage.binary_dilation(mask))
    fit = fit[np.linspace(0, len(fit) - 1, min(len(fit), 1400), dtype=int)]
    inside = np.argwhere(ndimage.binary_erosion(mask))
    if len(inside) < 64:
        raise ValueError("Registration foreground too small")
    points = inside[np.linspace(0, len(inside) - 1, min(512, len(inside)), dtype=int)]
    return fit, points


def sample(volume, coordinates):
    return ndimage.map_coordinates(volume, coordinates.T, order=1, mode="nearest", prefilter=False)


def finite_product(left, right):
    # Some BLAS builds set spurious floating-point flags. Check the actual result.
    with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
        result = left @ right
    if not np.isfinite(result).all():
        raise ValueError("Non-finite matrix product")
    return result


def aligned_patterns(data, reference, fit, points, header_shift=None):
    """Align each coarse volume to one viewing reference; regress nuisance per run."""
    center = fit.mean(axis=0)
    relative = fit - center
    target = sample(reference, fit)
    observations = np.empty((len(data), len(points)))
    motion = np.zeros((len(data), 6))
    for t, volume in enumerate(data):
        params = np.zeros(6) if t == 0 else motion[t - 1].copy()
        gradients = np.gradient(volume)
        for _ in range(7):
            rotation = Rotation.from_rotvec(params[3:]).as_matrix()
            offset = finite_product(relative, rotation.T)
            coords = offset + center + params[:3]
            if header_shift is not None:
                coords += header_shift
            residual = target - sample(volume, coords)
            gradient = np.column_stack([sample(g, coords) for g in gradients])
            jacobian = np.column_stack([gradient, np.cross(offset, gradient)])
            step = np.linalg.lstsq(jacobian, residual, rcond=None)[0]
            params[:3] += np.clip(step[:3], -.4, .4)
            params[3:] += np.clip(step[3:], -.035, .035)
            if np.linalg.norm(step[:3]) + 8 * np.linalg.norm(step[3:]) < .015:
                break
        motion[t] = params
        rotated = Rotation.from_rotvec(params[3:]).apply(points - center)
        coords = rotated + center + params[:3]
        if header_shift is not None:
            coords += header_shift
        observations[t] = sample(volume, coords)
    time = np.linspace(-1, 1, len(data))
    design = np.column_stack([np.ones(len(time)), time, time**2, motion, observations.mean(axis=1)])
    residual = observations - finite_product(design, np.linalg.lstsq(design, observations, rcond=None)[0])
    scale = residual.std(axis=0)
    return residual / np.where(scale > 1e-8, scale, 1), motion


def movie_segments(cache, run=1, sources=SOURCES):
    from openpyxl import load_workbook
    if run not in (1, 2):
        raise ValueError("Expected viewing run 1 or 2")
    path = source(cache, f"task-movie_run-{run:02}_events.tsv", sources)
    with path.open() as f:
        movies = list(csv.DictReader(f, delimiter="\t"))[1:]
    if len(movies) != 5:
        raise ValueError("Expected five viewing templates")
    films = [(i, float(r["onset"]), float(r["onset"]) + float(r["duration"]))
             for i, r in enumerate(movies, 1 + 5 * (run - 1))]
    wb = load_workbook(source(cache, "FilmFestival_movie_annotation_JL.xlsx", sources), read_only=True, data_only=True)
    scenes = []
    film = 5 * (run - 1) - 1
    active = None
    offset = 0
    for row in list(wb.worksheets[0].values)[1:]:
        if row[0]:
            active = row[0]
        if active != f"Run {run}":
            if run == 2 and active == "Run 1" and row[2] is not None:
                offset = max(offset, int(row[2]))
            continue
        if row[1]:
            film += 1
        if row[2] is not None and film >= films[0][0]:
            minutes, seconds = divmod(round(100 * float(row[3])), 100)
            if seconds >= 60:
                raise ValueError("Unexpected segment time notation")
            scenes.append((offset + int(row[2]), film, 60 * minutes + seconds))
    wb.close()
    ends = [x[2] for x in scenes[1:]] + [films[-1][2]]
    return films, [(s, f, a, b) for (s, f, a), b in zip(scenes, ends) if b - a >= 6]


def pack(**values):
    f = io.BytesIO()
    np.savez(f, **values)
    return f.getvalue()


def seal(cache, output, person, sources=SOURCES, *, movie_run=1, recall_run=1,
         width=WIDTH, annotations=SOURCES):
    films, scenes = movie_segments(cache, movie_run, annotations)
    def scan(task, run):
        return volumes(source(cache, f"sub-{person}_task-{task}_run-{run:02}_bold.nii.gz", sources))
    viewing, affine = scan("movie", movie_run)
    reference = np.median(viewing[4:40], axis=0)
    fit, points = mask_and_points(reference)
    movie, movie_motion = aligned_patterns(viewing, reference, fit, points)
    del viewing
    recalling, other = scan("recall", recall_run)
    shift = grid_shift(affine, other)
    recall, recall_motion = aligned_patterns(recalling, reference, fit, points, shift)
    times = (np.arange(len(movie)) - LAG + .5) * TR
    def pattern(start, stop):
        rows = movie[(times >= start) & (times < stop)]
        if len(rows) == 0:
            raise ValueError("Empty viewing pattern")
        return rows.mean(axis=0)
    n = (len(recall) - LAG) // width
    windows = recall[LAG:LAG + n * width].reshape(n, width, len(points)).mean(axis=1)
    payload = pack(version=np.array(1), films=np.array([pattern(a, b) for _, a, b in films], "<f4"),
                   scenes=np.array([pattern(a, b) for _, _, a, b in scenes], "<f4"),
                   scene_id=np.array([s for s, _, _, _ in scenes], "<i2"),
                   scene_film=np.array([f for _, f, _, _ in scenes], "u1"), windows=windows.astype("<f4"))
    image = program_nor(payload)
    if read_nor(image) != payload:
        raise ValueError("NOR contents changed on programming")
    atomic_write(output, image)
    audit = dict(person=person, windows=n, locations=len(points), scene_candidates=len(scenes),
                stored_bytes=len(payload), max_translation_grid_units=[
                    float(np.linalg.norm(m[:, :3], axis=1).max()) for m in (movie_motion, recall_motion)])
    if shift is not None:
        audit["header_shift_grid"] = shift.tolist()
        center = fit.mean(axis=0)
        upper = np.array(reference.shape) - 1
        valid = []
        for pose in recall_motion:
            locations = Rotation.from_rotvec(pose[3:]).apply(points - center) + center + pose[:3] + shift
            valid.append(int(np.all((locations >= 0) & (locations <= upper), axis=1).sum()))
        audit["minimum_in_field_locations"] = min(valid)
    return audit


def grid_shift(viewing_affine, recall_affine):
    if np.allclose(viewing_affine, recall_affine, atol=1e-4, rtol=0):
        return None
    if not np.allclose(viewing_affine[:3, :3], recall_affine[:3, :3], atol=1e-4, rtol=0):
        raise ValueError("Run axes or voxel spacing differ")
    displacement = viewing_affine[:3, 3] - recall_affine[:3, 3]
    return np.linalg.solve(recall_affine[:3, :3], displacement) / 4


def correlations(windows, patterns):
    def unit(data):
        x = data.astype(float)
        x -= x.mean(axis=1, keepdims=True)
        norms = np.linalg.norm(x, axis=1, keepdims=True)
        if not np.isfinite(norms).all() or (norms < 1e-10).any():
            raise ValueError("Invalid spatial pattern")
        return x / norms
    scores = finite_product(unit(windows), unit(patterns).T)
    if not np.isfinite(scores).all() or (np.abs(scores) > 1 + 1e-10).any():
        raise ValueError("Invalid correlation result")
    return scores


def decode(bank, output):
    with np.load(io.BytesIO(read_nor(bank.read_bytes())), allow_pickle=False) as d:
        if int(d["version"]) != 1:
            raise ValueError("Unsupported film archive")
        scores = pack(film_scores=correlations(d["windows"], d["films"]),
                      scene_scores=correlations(d["windows"], d["scenes"]),
                      scene_id=d["scene_id"], scene_film=d["scene_film"])
    atomic_write(output, scores)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="action", required=True)
    f = verbs.add_parser("fetch")
    f.add_argument("cache", type=Path)
    s = verbs.add_parser("seal")
    s.add_argument("person", choices=PEOPLE)
    s.add_argument("cache", type=Path)
    s.add_argument("output", type=Path)
    d = verbs.add_parser("decode")
    d.add_argument("bank", type=Path)
    d.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "fetch":
        fetch(args.cache)
    elif args.action == "seal":
        print(json.dumps(seal(args.cache, args.output, args.person)))
    else:
        decode(args.bank, args.output)


if __name__ == "__main__":
    main()
