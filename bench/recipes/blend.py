"""Choose a level, trend and seasonal mixture using past forecast errors."""

import numpy as np


def forecast(y, h, season):
    p = season
    t = np.arange(1, h + 1)

    def pool(x):
        m = min(6, len(x) // p)
        a = x[-m * p :].reshape(m, p)
        level = a.mean(axis=1)
        smooth = np.average(x[-min(p, 8) :], weights=0.65 ** np.arange(min(p, 8))[::-1])
        pattern = np.average(
            a - level[:, None], axis=0, weights=0.72 ** np.arange(m)[::-1]
        )
        repeat = np.resize(a[-1], h)
        season_adj = np.resize(pattern, h)
        slope = np.median(np.diff(level)) / p if m > 1 else 0
        recent = x[-min(len(x), max(12, 2 * p)) :]
        axis = np.arange(len(recent)) - (len(recent) - 1) / 2
        slope2 = axis @ recent / (axis @ axis)
        trend = (0.5 * slope + 0.5 * slope2) * (1 - 0.95**t) / 0.05
        current = np.mean(x[-min(4, p) :] - pattern[-min(4, p) :])
        return np.array(
            [
                np.repeat(x[-1], h),
                np.repeat(smooth, h),
                repeat,
                season_adj + level[-1],
                season_adj + current + 0.65 * trend,
                0.6 * season_adj + 0.4 * level[-1] + 0.6 * current + trend,
                smooth + 0.5 * trend,
                np.resize(a.mean(axis=0), h),
            ]
        )

    errors = []
    for end in range(len(y) - h, max(p * 2, 16) - 1, -max(h // 2, 1)):
        pred = pool(y[:end])
        target = y[end : end + h]
        errors.append(np.abs(pred - target) / (np.abs(pred) + np.abs(target) + 1e-9))
        if len(errors) >= 6:
            break
    prior = np.array([1.0, 1.0, 0.6, 1.0, 1.2, 1.0, 0.8, 0.3])
    if errors:
        e = np.average(
            np.mean(errors, axis=2), axis=0, weights=0.85 ** np.arange(len(errors))
        )
        prior /= (e + 0.18 * e.mean() + 1e-6) ** 3
    out = np.average(pool(y), axis=0, weights=prior)
    return np.maximum(out, 0) if y.min() >= 0 else out
