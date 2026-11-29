# Created by Type-Here - fat.py
# HU threshold, 3D-erosion, counters, volumes
#
# Slice index convention: 0-based, `start` and `end` are both INCLUSIVE
# (the cranial and caudal slices picked by the user, as in the R workflow).
# ImageJ slice numbers are 1-based: subtract 1 before passing them here.
# The edge slices `start` and `end` are used only as neighbors: voxels are
# counted on slices start+1 .. end-1, matching the original R code.

import numpy as np
from scipy.ndimage import binary_erosion

def count_3d(volume:np.ndarray, start:int , end:int, lo=-250, hi=-24.21) -> int:
    """
    Count the number of voxels in a 3D-erosion volume that fall within a specified range.
    It counts a 3x3x3 cube of voxels, counting only the center voxel if the surrounding voxels are within the specified range.

    Args:
        volume (np.ndarray): The 3D volume data.
        start (int): First slice of the range (0-based, inclusive, neighbor only).
        end (int): Last slice of the range (0-based, inclusive, neighbor only).
        lo (float): The lower threshold for voxel values.
        hi (float): The upper threshold for voxel values.

    Returns:
        int: The count of voxels within the specified range.
    """
    if not isinstance(volume, np.ndarray):
        raise TypeError("Volume must be a numpy ndarray.")
    if volume.ndim != 3:
        raise ValueError("Volume must be a 3D array.")
    if start < 0 or end < 0:
        raise ValueError("Start index and end index values must be positive.")
    if start >= volume.shape[0] or end >= volume.shape[0]:
        raise ValueError("Start and end indices must be within the bounds of the volume.")
    if end - start < 2:
        raise ValueError("The range must span at least 3 slices (end - start >= 2).")

    # Boolean Mask on the selected range only
    sub = volume[start:end + 1]
    mask = (sub >= lo) & (sub <= hi)

    # 3D Erosion
    eroded = binary_erosion(mask, structure=np.ones((3, 3, 3), dtype=bool), border_value=0)

    # Drop edge slices (neighbors only), Count and Return
    return int(np.count_nonzero(eroded[1:-1]))