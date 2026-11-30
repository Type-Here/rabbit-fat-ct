# Created by Type-Here - roi.py
# Compute slice range / points, body mask
import dataclasses
import json
from os import PathLike

import numpy as np
import matplotlib.path
from dataclasses import dataclass
from typing import Tuple, List

# Via CLI: manual slice and poligon (JSON)
# Main functions - Full pipeline in main.

@dataclass
class ROI:
    start: int
    end: int
    polygon: List[Tuple[float, float]]
    slice_shape: Tuple[int, int]
    mask_value: int
    offset: float


def _load_json(path) -> dict:
    with open(path) as f:
        return json.load(f)

def _save_json(path, data: dict) -> None:
    with open(path, 'w') as f:
        json.dump(data, f, indent=2)


def load_roi(path:str | PathLike, slice_shape:Tuple[int, int]=None,
             out_mask_value=None, offset=0.0) -> ROI:
    """
    Load ROI data from a JSON file and return a ROI instance.
    Args:
        path: path to the JSON file containing ROI data.
        slice_shape: Shape of the ROI to be loaded.
        out_mask_value: Value to use outside the mask
        offset: Offset to apply to the polygon coordinates.
    Returns:

    """
    _dict = _load_json(path)
    for key in ['start', 'end', 'polygon']:
        if key not in _dict:
            raise ValueError(f"Missing key '{key}' in ROI JSON file.")
    shape = slice_shape if slice_shape is not None else _dict.get('slice_shape')
    m_val = out_mask_value if out_mask_value is not None else _dict.get('mask_value')
    if shape is None or m_val is None:
        raise ValueError("slice_shape and mask_value must be given as arguments or in the ROI JSON.")
    shape = tuple(shape)
    points = [tuple(map(float, p)) for p in _dict['polygon']]
    return ROI(start=int(_dict['start']), end=int(_dict['end']), polygon=points,
               slice_shape=shape, mask_value=m_val, offset=offset)


def save_roi(path: str, roi: ROI) -> None:
    data = dataclasses.asdict(roi)
    data['start'], data['end'] = int(roi.start), int(roi.end) # numpy ints are not JSON-serializable
    data['polygon'] = [[float(x), float(y)] for x, y in roi.polygon] # build new plain-float pairs
    _save_json(path, data)


def validate_roi(roi: ROI, volume_shape: Tuple[int, int, int]) -> ROI:
    """Check ROI against a volume shape (n_slices, rows, cols); raise ValueError if invalid."""
    n_slices, rows, cols = volume_shape
    if not 0 <= roi.start < roi.end < n_slices:
        raise ValueError(f"Slice range must satisfy 0 <= start < end <= {n_slices}-1.")
    if roi.end - roi.start < 2:
        raise ValueError("Slice range must span at least 3 slices (end - start >= 2): "
                         "edge slices are neighbors only.")
    if len(roi.polygon) < 3:
        raise ValueError("Polygon must have at least 3 points.")
    for x, y in roi.polygon:
        if not (0 <= x <= cols and 0 <= y <= rows):
            raise ValueError(f"Point ({x}, {y}) is outside the image ({cols}x{rows}).")
    return roi

def _polygon_to_mask(points, shape, offset=0.0) -> np.ndarray:
    """
    Rasterize a closed polygon into a 2D boolean mask (True inside the polygon).

    Args:
        points: Polygon vertices [(x, y), ...] in pixel coordinates (x = column, y = row), at least 3.
        shape: (rows, cols) of the slice.
        offset: Offset to apply if different pixel conventions are used

    Returns:
        np.ndarray: bool array of shape (rows, cols).
    """
    # Validation
    if len(shape) != 2:
        raise ValueError(f"Shape must be 2D (rows, cols), got {shape}.")
    rows, cols = shape
    pts = np.asarray(points, dtype=float) # (N, 2) array of (x, y)
    if pts.ndim != 2 or pts.shape[1] != 2 or len(pts) < 3:
        raise ValueError("Polygon must be a list of at least 3 (x, y) points.")
    for x, y in pts:
        if not (0 <= x <= cols and 0 <= y <= rows): # x = column, y = row
            raise ValueError(f"Point ({x}, {y}) is outside the image ({cols}x{rows}).")

    # Pixel grid
    yy, xx = np.mgrid[0:rows, 0:cols] # row / column index of every pixel
    coords = np.column_stack([xx.ravel(), yy.ravel()]) + offset # (rows*cols, 2) pixel centres as (x, y) + offset

    # Inside / outside test (radius=0 fixed so edge pixels are always handled the same way)
    inside = matplotlib.path.Path(pts).contains_points(coords, radius=0)

    # Back to image shape
    return inside.reshape(rows, cols)

def roi_to_mask(roi: ROI) -> np.ndarray:
    """
    Rasterize a ROI into a 2D boolean mask (True inside the ROI).
    Args:
        roi: ROI to mask.
    Returns:
        np.ndarray: bool array of shape (slices, rows, cols).
    """
    if not isinstance(roi, ROI):
        raise TypeError("ROI must be an instance of ROI Dataclass.")
    return _polygon_to_mask(roi.polygon, roi.slice_shape, roi.offset)  # 2D mask for the polygon

def apply_mask(volume: np.ndarray, mask: np.ndarray, fill_value=-2000) -> np.ndarray:
    """
    Apply a 2D or 3D boolean mask to a 3D volume, returning only the voxels where mask is True.

    Args:
        volume: 3D array of shape (slices, rows, cols).
        mask: 2D or 3D boolean array of the same shape.
        fill_value: Value to fill voxels outside the mask, default -2000.
    Returns:
        volume: Filtered 3D array of shape (slices, rows, cols).
    """
    if not isinstance(volume, np.ndarray) or not isinstance(mask, np.ndarray):
        raise TypeError("Both volume and mask must be numpy ndarrays.")
    if volume.ndim == mask.ndim == 3:
        if volume.shape != mask.shape:
            raise ValueError("Volume and mask must have the same shape.")
        return np.where(mask, volume, fill_value)
    if mask.ndim == 2:
        if volume.shape[1:] != mask.shape:
            raise ValueError("Volume x,y and 2d mask must have the same shape.")
        print("2D Mask received: applying same mask to all layers")
        return np.where(mask[None, :, :], volume, fill_value)

    else:
        raise ValueError("Mask must be 2D or 3D array or Volume dimension is not correct.")
