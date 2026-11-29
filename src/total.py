# Created by Type-Here - total.py
# Compute total mass, either by numpy or by histograms (per-HU histogram via np.unique).
from typing import Union, Tuple

import numpy as np


def mask_roi(volume: np.ndarray, roi:np.ndarray) -> np.ndarray:
    """
    Use Boolean Mask array to filter a volume array, returning only the values in specified region of interest.
    :param volume: Volume in voxels
    :param roi: Region of interest mask (boolean array)
    :return: Filtered volume in specified region of interest
    """
    if not isinstance(volume, np.ndarray):
        raise TypeError("Volume must be a numpy ndarray.")
    if not isinstance(roi, np.ndarray):
        raise TypeError("ROI must be a numpy ndarray.")
    if volume.shape != roi.shape:
        raise ValueError("Volume and ROI must have the same shape.")
    return volume[roi]

def total(volume:np.ndarray, min_hu = -250,
          max_hu = 1700, method="quick") -> Union[int, Tuple[int, dict[int, int]]]:
    """
    Compute the total volume of voxels within a specified range of Hounsfield Units (HU) in a 3D volume.
    Used to compute the total mass of a rabbit.
    Methods:
        - "quick": Uses numpy to count the number of voxels within the specified range.
        - "histogram": Computes volume by HU unit first, then total. Useful to QC and Data Analysis.
    Args:
        volume: Voxels in 3D volume
        min_hu: Minimum HU value
        max_hu: Maximum HU value
        method: either "quick" or "histogram"
    Returns:
         int voxel count if method is "quick"; tuple (total voxel count, {HU value: count}) if method is "histogram"
    """
    if not isinstance(volume, np.ndarray):
        raise TypeError("Volume must be a numpy ndarray.")

    if method == "quick":
        return int(np.count_nonzero((volume >= min_hu) & (volume <= max_hu)))
    elif method == "histogram":
        # rint: round to nearest integer
        offset = int(np.rint(min_hu))
        # in-range voxels, rounded to HU, shifted to start at 0
        values = np.rint(volume[(volume >= min_hu) & (volume <= max_hu)]).astype(np.int64) - offset
        counts = np.bincount(values.ravel()) # counts[i] = number of voxels with HU == i + offset
        nonzero = np.flatnonzero(counts) # indices of non-empty bins
        histo = {int(i) + offset: int(counts[i]) for i in nonzero} # map back to {HU value: count}
        return int(counts.sum()), histo # total voxel count and per-HU histogram
    else:
        raise ValueError("Method must be either 'quick' or 'histogram'.")