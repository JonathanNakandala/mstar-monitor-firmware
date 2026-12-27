"""Levenberg-Marquardt with soft-L1 weights, on numpy alone."""

import numpy as np


def least_squares(miss, start, steps: int = 40, soft: float = 8.0) -> np.ndarray:
    """The `x` that makes `miss(x)` small. Residuals beyond `soft` count less than their square. It stops after three small
    gains in a row, or when no step gains."""
    x = np.array(start, dtype=float)
    r = miss(x)

    def cost(r):
        return (2 * soft**2 * (np.sqrt(1 + (r / soft) ** 2) - 1)).sum()

    now, damp, small, unit = cost(r), 1e-2, 0, np.eye(len(x))
    for _ in range(steps):
        slope = np.array([(miss(x + 1e-4 * e) - r) / 1e-4 for e in unit]).T
        weight = 1 / np.sqrt(1 + (r / soft) ** 2)
        normal = slope.T @ (slope * weight[:, None])
        gradient = slope.T @ (weight * r)
        scale = np.diag(np.diag(normal) + 1e-9)
        while damp < 1e9:
            new = x - np.linalg.solve(normal + damp * scale, gradient)
            new_r = miss(new)
            then = cost(new_r)
            if then < now:
                break
            damp *= 4
        else:
            break
        gain = 1 - then / now
        x, r, now, damp = new, new_r, then, max(damp / 5, 1e-7)
        small = small + 1 if gain < 1e-4 else 0
        if small == 3:
            break
    return x
