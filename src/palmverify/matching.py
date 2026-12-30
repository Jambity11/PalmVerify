"""Shared scoring primitives for unit-length palm features."""

import numpy as np


def sample_similarities(queries: np.ndarray, samples: np.ndarray) -> np.ndarray:
    """Each column represents one stored unit vector, in enrollment order."""
    return np.clip(queries @ samples.T, -1.0, 1.0)


def template_penalties(templates: np.ndarray) -> np.ndarray:
    """M8: average and twice the spread of each hand's similarities to other hands."""
    if len(templates) < 2:
        raise ValueError("Peer calibration requires at least two templates.")
    peers = np.sort(templates @ templates.T, axis=1)[:, :-1]
    return peers.mean(1) + 2 * peers.std(1)
