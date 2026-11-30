# Phase 1 - DICOM Read and HU Volume
# Load the series
# Order by ImagePositionPatient/InstanceNumber
# Apply RescaleSlope*pixel + RescaleIntercept
# Extract spacing/thickness/PatientID
# Check: shape, range HU, slice order match ImageJ original code output.

from typing import Union
import pydicom as dcm
from pydicom.errors import InvalidDicomError
import numpy as np
import os

def load_dicom_files(path: Union[str, os.PathLike]) -> dict:
    """
    Load DICOM files from a given directory and return a dictionary containing the image data and metadata.
    Dictionary Keys:
    - volume: ndarray with dicom images as volume
    - spacing: tuple with (slice_thickness, pixel_spacing_y, pixel_spacing_x)
    - patient_id: str with the PatientID from the DICOM metadata
    - slice_thickness: float with dicom images as slices
    - n_slices: int, number of DICOM slices

    Args:
        path (str): The path to the directory containing DICOM files.
    Returns:
        dict: A dictionary containing the image data and metadata.
    """
    if not os.path.exists(path):
        raise FileNotFoundError(f"The specified path '{path}' does not exist.")
    slices = []
    # read subfolders also
    for root, dirs, files in os.walk(path):
        dirs.sort()
        for name in sorted(files):
            full = os.path.join(root, name)
            try:
                ds = dcm.dcmread(full)
            except (InvalidDicomError, OSError):
                print(f"Warning: File '{full}' is not a valid DICOM file and will be skipped.")
                continue
            if hasattr(ds, "PixelData"):
                slices.append(ds)
    if not slices:
        raise ValueError(f"No DICOM images found in '{path}'.")

    series_ids = {str(getattr(s, "SeriesInstanceUID", "")) for s in slices}
    if len(series_ids) > 1:
        raise ValueError(f"Multiple DICOM series found in '{path}': {sorted(series_ids)}. Keep only one series per folder.")

    if all(hasattr(s, "InstanceNumber") for s in slices):
        slices.sort(key=lambda s: int(s.InstanceNumber))

    volume = np.stack([
        s.pixel_array.astype(np.float32) * float(getattr(s, "RescaleSlope", 1))
        + float(getattr(s, "RescaleIntercept", 0))
        for s in slices
    ])

    first = slices[0]
    pixel_spacing = [float(v) for v in first.PixelSpacing]
    if len(slices) > 1 and all(hasattr(s, "ImagePositionPatient") for s in slices):
        thickness = abs(float(slices[1].ImagePositionPatient[2]) - float(slices[0].ImagePositionPatient[2]))
    else:
        thickness = float(getattr(first, "SliceThickness", 1.0))

    return {
        "volume": volume,
        "spacing": (thickness, pixel_spacing[0], pixel_spacing[1]),
        "slice_thickness": thickness,
        "pixel_spacing": pixel_spacing,
        "patient_id": str(getattr(first, "PatientID", "")),
        "n_slices": len(slices),
    }
