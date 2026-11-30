# Created by Type-Here - analysis.py
# Core computation shared by main.py (CLI) and viewer.py (GUI).
# No file reading and no GUI here: it receives an already loaded volume and a ROI, and returns the numbers.
from typing import Callable, Optional

import numpy as np

from fat import count_3d
from roi import ROI, validate_roi, roi_to_mask, apply_mask
from total import total


def run_analysis(volume: np.ndarray, spacing, roi: ROI, config: dict, patient_id: str = "",
                 progress: Optional[Callable[[str], None]] = None) -> dict:
    """
    Fat and total voxel counts inside the ROI, volumes and fat percentage.

    Fat (3D erosion) and total are counted on the SAME region: slices start+1 .. end-1 (start/end are
    neighbors only, as in the original R code) and inside the polygon (outside = roi.mask_value).

    Args:
        volume: HU volume (slices, rows, cols); not modified.
        spacing: voxel size in mm (z, y, x), from dicom_io.load_dicom_files.
        roi: validated or not (it is validated here).
        config: dict from utils.load_config (HU thresholds).
        patient_id: copied into the result row.
        progress: optional callback receiving a short message before each step (print, a GUI label, ...).

    Returns:
        dict: one result row, ready for utils.save_csv (column name -> value).
    """
    def report(message):
        if progress is not None:
            progress(message)

    fat_lo, fat_hi = config['fat_thresholds']['min_hu'], config['fat_thresholds']['max_hu']
    tot_lo, tot_hi = config['total_thresholds']['min_hu'], config['total_thresholds']['max_hu']

    report("Validating ROI...")
    validate_roi(roi, volume.shape)

    report("Building body mask...")
    # apply_mask returns a new array: the caller's volume (e.g. the one shown in the viewer) stays untouched
    masked = apply_mask(volume, roi_to_mask(roi), fill_value=roi.mask_value)

    report("Counting fat voxels (3D erosion)...")
    fat_voxels = count_3d(masked, roi.start, roi.end, lo=fat_lo, hi=fat_hi)

    report("Counting total voxels...")
    total_voxels = total(masked[roi.start + 1:roi.end], min_hu=tot_lo, max_hu=tot_hi, method="quick")

    report("Computing volumes...")
    voxel_mm3 = float(spacing[0] * spacing[1] * spacing[2])
    fat_mm3 = fat_voxels * voxel_mm3
    total_mm3 = total_voxels * voxel_mm3

    return {
        "patient_id": patient_id,
        "start": roi.start,
        "end": roi.end,
        "fat_voxels": fat_voxels,
        "total_voxels": total_voxels,
        "voxel_mm3": round(voxel_mm3, 6),
        "fat_mm3": round(fat_mm3, 3),
        "total_mm3": round(total_mm3, 3),
        "fat_ml": round(fat_mm3 / 1000, 3),
        "total_ml": round(total_mm3 / 1000, 3),
        "fat_percentage": round(fat_voxels / total_voxels * 100, 3) if total_voxels else None,
        "fat_min_hu": fat_lo,
        "fat_max_hu": fat_hi,
        "total_min_hu": tot_lo,
        "total_max_hu": tot_hi,
        "polygon_offset": roi.offset,
    }


def format_result(row: dict) -> str:
    """Short human-readable summary of a run_analysis row (used by the CLI and the viewer dialog)."""
    pct = "n/a (total is zero)" if row["fat_percentage"] is None else f"{row['fat_percentage']:.3f} %"
    return (f"Fat:        {row['fat_voxels']:,} voxels  =  {row['fat_mm3']:,.1f} mm³  ({row['fat_ml']:,.3f} mL)\n"
            f"Total:      {row['total_voxels']:,} voxels  =  {row['total_mm3']:,.1f} mm³  ({row['total_ml']:,.3f} mL)\n"
            f"Fat / total: {pct}\n"
            f"Slices {row['start']}..{row['end']} (counted {row['start'] + 1}..{row['end'] - 1}), "
            f"voxel {row['voxel_mm3']} mm³")
