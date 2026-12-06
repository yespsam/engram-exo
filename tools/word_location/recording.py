"""Read native BioSemi sample intervals and match trigger pairs to behavioral time."""
import numpy as np


class Recording:
    def __init__(self, path):
        with path.open('rb') as stream:
            header = stream.read(256)
            count = int(header[252:256])
            channel_header = stream.read(count * 256)
        fields = []
        start = 0
        for width in (16, 80, 8, 8, 8, 8, 8, 80, 8, 32):
            fields.append([channel_header[start + j*width:start + (j+1)*width].decode().strip()
                           for j in range(count)])
            start += count * width
        self.channels = fields[0]
        self.rate = int(fields[8][0])
        if (header[:8] != b'\xffBIOSEMI' or float(header[244:252]) != 1
                or set(fields[8]) != {'2048'} or int(header[184:192]) != 256*(count+1)):
            raise ValueError('Unexpected BDF layout or sample clock')
        self.pairs = [(self.channels.index(l), self.channels.index(r)) for l, r in
                      [('P3', 'P4'), ('O1', 'O2'), ('T5', 'T6'), ('OLE', 'ORE'), ('ALE', 'BLE')]]
        pmin, pmax, dmin, dmax = (np.array(v, dtype=float) for v in fields[3:7])
        self.scale = (pmax-pmin)/(dmax-dmin)
        self.bias = pmin - dmin*self.scale
        if any(fields[2][i] != 'uV' for pair in self.pairs for i in pair):
            raise ValueError('Expected electrode values in microvolts')
        self.raw = np.memmap(path, mode='r', dtype=np.uint8, offset=256*(count+1),
                             shape=(int(header[236:244]), count, self.rate, 3))

    def trigger_pairs(self):
        status = self.raw[:, self.channels.index('Status'), :, 0].ravel()
        edges = np.flatnonzero((status != np.r_[0, status[:-1]]) & (status != 0))
        codes = status[edges]
        i = np.flatnonzero((codes[:-1] == 1) & (codes[1:] == 2))
        separation = (edges[i+1]-edges[i])/self.rate
        good = np.abs(separation-2.3) < .015
        return np.column_stack((edges[i[good]], edges[i[good]+1]))

    def epoch(self, onset, end_ms=1200):
        if end_ms not in (400, 1200):
            raise ValueError("Unsupported observation window")
        # Boundaries use the first native sample at or after each physical time.
        edges = onset + np.ceil(np.arange(-200, end_ms + 1, 4)*self.rate/1000).astype(int)
        ticks = np.arange(edges[0], edges[-1])
        if ticks[0] < 0 or ticks[-1] >= self.raw.shape[0]*self.rate:
            raise ValueError('Epoch crosses recording boundary')
        rec, sample = divmod(ticks, self.rate)
        def microvolts(channel):
            tri = self.raw[rec, channel, sample].astype(np.int32)
            unsigned = tri[:, 0] + (tri[:, 1] << 8) + (tri[:, 2] << 16)
            digital = (unsigned ^ 0x800000) - 0x800000
            return digital*self.scale[channel] + self.bias[channel]
        native = np.column_stack([microvolts(l)-microvolts(r) for l, r in self.pairs])
        native -= native[:onset-edges[0]].mean(axis=0)
        ok = np.isfinite(native).all() and np.max(np.abs(native[:, :3])) <= 150
        sums = np.add.reduceat(native, edges[:-1]-edges[0], axis=0)
        wave = (sums/np.diff(edges)[:, None])[75:]  # Begin at 100 ms after this anchor.
        return wave[:, :3], wave[:, 3:].reshape(-1, 25, 2).mean(axis=1).ravel(), bool(ok)


def match_blocks(pairs, rate, trials):
    if len(pairs) == 0:
        raise ValueError('No cue/word trigger pairs')
    rt = np.array([row['rt'] for row in trials])
    blocks = np.array([row['block'] for row in trials])
    splits = np.flatnonzero(np.diff(pairs[:, 0]) > 20*rate) + 1
    # Eight successive response intervals identify a run. Sliding them allows
    # a missing pulse in the middle of a block without shifting later labels.
    width = 9
    if len(trials) < width:
        raise ValueError('Too few consecutive logged trials for clock matching')
    patterns = np.lib.stride_tricks.sliding_window_view(rt, width - 1)[:-1]
    same_block = blocks[:len(patterns)] == blocks[width-1:]
    candidates = [set() for _ in pairs]
    for indices in np.split(np.arange(len(pairs)), splits):
        for start in range(len(indices) - width + 1):
            ix = indices[start:start+width]
            delta = np.diff(pairs[ix, 0])*1000/rate - 3100
            hits = np.flatnonzero(same_block & np.all(np.abs(patterns-delta) <= 100, axis=1))
            if len(hits) == 1:
                for j, slot in enumerate(ix):
                    candidates[slot].add(int(hits[0]) + j)
    mapped = [(i, next(iter(js))) for i, js in enumerate(candidates) if len(js) == 1]
    if not mapped:
        raise ValueError('No uniquely timed run')
    trial_ids = np.array([j for _, j in mapped])
    if np.any(np.diff(trial_ids) <= 0):
        raise ValueError('Matched behavioral rows overlap or run backwards')
    residuals = [(pairs[v, 0]-pairs[u, 0])*1000/rate - 3100 - rt[j]
                 for (u, j), (v, k) in zip(mapped, mapped[1:])
                 if v == u+1 and k == j+1 and blocks[j] == blocks[k]]
    return {j: pairs[i] for i, j in mapped}, residuals
