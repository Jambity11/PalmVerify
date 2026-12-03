"""CPU-only spatial LBP features and similarity scoring."""

from pathlib import Path

import numpy as np
from PIL import Image
from skimage.feature import local_binary_pattern

GRID_SIZE = 4
CELL_SIZE = 32
RADIUS = 1
NEIGHBORS = 8
IMAGE_SIZE = GRID_SIZE * CELL_SIZE + 2 * RADIUS


def extract_feature(image: Image.Image) -> np.ndarray:
    """Describe a palm ROI using normalized local texture histograms."""
    gray = image.convert("L").resize((IMAGE_SIZE, IMAGE_SIZE), Image.Resampling.BILINEAR)
    codes = local_binary_pattern(np.asarray(gray), NEIGHBORS, RADIUS, method="uniform")
    # Ignore the pixels whose LBP neighborhoods extend beyond the image.
    interior = codes[RADIUS:-RADIUS, RADIUS:-RADIUS].astype(np.intp)
    histograms = []
    for row in range(0, len(interior), CELL_SIZE):
        for col in range(0, len(interior), CELL_SIZE):
            cell = interior[row:row + CELL_SIZE, col:col + CELL_SIZE]
            counts = np.bincount(cell.ravel(), minlength=NEIGHBORS + 2)
            histograms.append(counts)
    histogram = np.concatenate(histograms).astype(np.float64)
    return np.sqrt(histogram / histogram.sum())


def extract_feature_from_file(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return extract_feature(image)


def similarity(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    """Score individual features or corresponding rows of two feature arrays."""
    return np.clip(np.sum(first * second, axis=-1), 0.0, 1.0)
