"""Noise models for direction-unknown pulse timing and aligned readouts for recall."""
import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.linalg.blas import dgemm
from scipy.special import logsumexp

from tools import pulse_alignment as pa, pulse_jitter as pj
from tools.recognition import fit_ridge, ridge_scores
from tools.signal_injection import inject
from tools.spatial_encoding import voltage_bins
from tools.temporal_recall import STARTS

OFF = pa.OFFSETS
CENTER = len(OFF) // 2
NAMES = ('scalar', 'diagonal', 'spatial', 'temporal', 'full25', 'full05', 'full75')
PRIORS = ('uniform', 'gauss100', 'gauss200')
TIMES = ('map', 'mean', 'median')
READERS = ('fixed', 'hard', 'soft', 'evidence', 'gated')
REAL = ('fixed', 'hard', 'soft', 'voltage_alpha')


def mm(a, b):
    return dgemm(1., a, b)


def signals(record, trials):
    wave = pa.traces(record, trials)['trace']
    _, eyes = voltage_bins(record, trials, STARTS)
    return dict(trace=wave, ocular=eyes)


def bins(w):
    return w.reshape(len(w), 11, 25, 4).mean(axis=2).reshape(len(w), 44)


def coarse(w):
    return w.reshape(len(w), 55, 5, 4).mean(axis=2).reshape(len(w), 220)


def alpha(w):
    segment = w[:, (pa.TICKS >= 400) & (pa.TICKS < 1200)]
    segment = (segment - segment.mean(axis=1, keepdims=True)) * np.hanning(len(segment[0]))[None, :, None]
    freq = np.fft.rfftfreq(segment.shape[1], .004)
    power = np.abs(np.fft.rfft(segment, axis=1)[:, (freq >= 8) & (freq <= 12)]) ** 2
    return np.log(np.maximum(power.sum(axis=1), 1e-12))


def bank(segment_ms=100, amplitude=pj.AMPLITUDE, silent_pair=None):
    rel = pa.TICKS[None, :] - OFF[:, None] - 650
    # Rectangles centered at 650 ms. At 100 ms this exactly reproduces 500/600/700/800.
    height = .5 * ((rel >= -1.5*segment_ms) & (rel < 1.5*segment_ms))
    height += .5 * ((rel >= -.5*segment_ms) & (rel < .5*segment_ms))
    result = np.repeat((amplitude * height)[:, :, None], 4, axis=2)
    if silent_pair is not None:
        result[:, :, silent_pair] = 0.
    return result


def covariance(x, name):
    residual = x - x.mean(axis=0)
    n = len(x)
    var = np.mean(residual**2, axis=0)
    if name == 'scalar':
        return np.eye(220) * var.mean()
    if name == 'diagonal':
        return np.diag(var)
    if name == 'spatial':
        stacked = residual.reshape(-1, 4)
        cov = mm(stacked.T, stacked) / (n*55)
        return np.kron(np.eye(55), .75*cov + .25*np.diag(cov.diagonal()))
    if name == 'temporal':
        stacked = residual.reshape(n, 55, 4).transpose(0, 2, 1).reshape(-1, 55)
        cov = mm(stacked.T, stacked) / (n*4)
        return np.kron(.75*cov + .25*np.diag(cov.diagonal()), np.eye(4))
    fraction = {'full05': .05, 'full25': .25, 'full75': .75}[name]
    return (1-fraction)*mm(residual.T, residual)/n + fraction*np.diag(var)


class Likelihood:
    """Gaussian background plus either polarity of the known pulse at unknown time."""
    def __init__(self, x, name):
        template = coarse(bank())
        self.mean = x.mean(axis=0)
        cov = covariance(x, name)
        self.filters = cho_solve(cho_factor(cov, lower=True), template.T)
        self.cost = .5 * np.sum(template * self.filters.T, axis=1)

    def background(self, wave):
        return mm(coarse(wave)-self.mean, self.filters)

    def response(self, pulse):
        return mm(coarse(pulse), self.filters)


def likelihood_parts(projection, cost, prior):
    logprior = np.zeros(len(OFF)) if prior == 'uniform' else -.5*(OFF/int(prior[5:]))**2
    base = logprior - cost
    plus = projection + base
    minus = -projection + base
    logtime = np.logaddexp(plus, minus)
    return logtime, plus, minus


def posterior(logtime):
    exp = np.exp(logtime - logtime.max(axis=-1, keepdims=True))
    return exp / exp.sum(axis=-1, keepdims=True)


def time_index(prob, rule):
    if rule == 'zero':
        return np.full(prob.shape[:-1], CENTER, dtype=int)
    if rule == 'map':
        return pa.PREFERENCE[np.argmax(prob[..., pa.PREFERENCE], axis=-1)]
    if rule == 'median':
        return np.argmax(np.cumsum(prob, axis=-1) >= .5, axis=-1)
    return np.rint(np.sum(prob*OFF, axis=-1) / pj.STEP).astype(int) + CENTER


def read_grid(wave, model, *, response=False):
    """One signed score per candidate read time. A synthetic addition has no intercept or fill."""
    integ = np.pad(wave.cumsum(axis=1), ((0,0),(1,0),(0,0)))
    fill = np.zeros(44) if response else model['mean']
    cols = []
    for shift in OFF:
        feature = pa.aligned_features(integ, np.full(len(wave), shift), fill)
        value = np.sum(feature*(model['coef']/model['scale']), axis=1) if response else ridge_scores(model, feature)
        cols.append(value)
    return np.column_stack(cols)


def fit_pulse(wave, y):
    return fit_ridge(inject(bins(wave), y, pj.AMPLITUDE), y)


def read_methods(prob, plus, minus, scores, rule):
    candidate = time_index(prob, rule)
    hard = np.take_along_axis(scores, candidate[..., None], axis=-1)[..., 0]
    fixed = scores[..., CENTER]
    cdf = np.pad(prob.cumsum(axis=-1), [(0,0)]*(prob.ndim-1) + [(1,0)])
    confident = (cdf[..., 21:] - cdf[..., :-21]).max(axis=-1) > .5
    return dict(fixed=fixed, hard=hard, soft=np.sum(prob*scores, axis=-1),
                evidence=logsumexp(plus, axis=-1)-logsumexp(minus, axis=-1),
                gated=np.where(confident, hard, fixed)), candidate


def real_features(wave, likelihood, prior, rule, fill):
    q = posterior(likelihood_parts(likelihood.background(wave), likelihood.cost, prior)[0])
    integral = np.pad(wave.cumsum(axis=1), ((0,0),(1,0),(0,0)))
    hard = pa.aligned_features(integral, OFF[time_index(q, rule)], fill)
    soft = np.zeros((len(wave), 44))
    for j, shift in enumerate(OFF):
        soft += q[:, j, None] * pa.aligned_features(integral, np.full(len(wave), shift), fill)
    fixed = bins(wave)
    return dict(fixed=fixed, hard=hard, soft=soft, voltage_alpha=np.column_stack([fixed, alpha(wave)]))
