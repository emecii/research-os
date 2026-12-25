"""Damped trend on seasonally adjusted levels, blended across transforms."""

import numpy as np


def forecast(y, h, season):
    p = season
    n = len(y)
    scale = max(np.median(np.abs(y)), np.max(np.abs(y)) / 100, 1e-9)
    t = np.arange(1, h + 1)
    estimates = []
    for transform in (False, True):
        z = np.arcsinh(5 * y / scale) if transform else y / scale
        # Estimate a seasonal pattern after removing a centered local level.
        center = np.convolve(z, np.ones(p) / p, "valid")
        if p % 2 == 0:
            center = (center[1:] + center[:-1]) / 2
        ri = np.arange(len(center)) + p // 2
        residual = z[ri] - center
        cycles = min(10, len(ri) // p)
        if cycles < 2:
            estimates.append(np.repeat(y[-1], h))
            continue
        mat = residual[-cycles * p :].reshape(cycles, p)
        pattern = np.average(mat, axis=0, weights=0.85 ** np.arange(cycles)[::-1])
        signal = np.var(pattern)
        noise = np.mean(np.var(mat, axis=0))
        pattern *= max(0, 1 - noise / (cycles * signal + 1e-12))
        phase = ri[-1] + 1
        adjusted = z - pattern[(np.arange(n) - phase) % p]
        alphas = np.array([0.1, 0.2, 0.35, 0.55, 0.75, 0.95, 1.0])
        levels = np.full(len(alphas), adjusted[0])
        losses = np.zeros_like(levels)
        for point in adjusted[1:]:
            losses = 0.985 * losses + np.abs(point - levels)
            levels += alphas * (point - levels)
        weights = 1 / (losses + 1e-9) ** 6
        level = np.average(levels, weights=weights)
        slopes = []
        for k in (max(16, 2 * p), max(40, 4 * p), n):
            tail = adjusted[-k:]
            x = np.arange(len(tail)) - (len(tail) - 1) / 2
            slopes.append(x @ tail / (x @ x))
        slope = np.median(slopes)
        drift = slope * 0.68 * (1 - 0.96**t) / 0.04
        result = level + drift + pattern[(np.arange(n, n + h) - phase) % p]
        estimates.append(
            scale * np.sinh(np.clip(result, -12, 12)) / 5
            if transform
            else scale * result
        )
    ans = np.mean(estimates, axis=0)
    return np.clip(ans, 0 if y.min() >= 0 else -5 * max(abs(y)), 5 * max(abs(y)))
