# Rabbit Fat CT

Whole-body fat estimation in rabbits from CT DICOM images.

It reproduces the ImageJ + R workflow used for
[Pongvittayanon et al., *Optimizing CT-Based Models for Predicting Whole-Body Fat in Rabbits*,
Vet Radiol Ultrasound 2026](https://onlinelibrary.wiley.com/doi/full/10.1111/vru.70160)
in a single program: open the CT, pick the first and last slice, draw the body outline, run.
The counts are identical to the original scripts (see [Validation](#validation)); the 3D fat count takes
well under a second instead of minutes.

---

## For users

### Install

Download the file for your computer from the **Releases** page of this repository, unzip it, and open:

| System | File | Open |
|---|---|---|
| Windows 10/11 | `RabbitFatCT-windows.zip` | `RabbitFatCT\RabbitFatCT.exe` |
| macOS (Apple Silicon, M1 or newer) | `RabbitFatCT-macos-arm64.zip` | `RabbitFatCT.app` |
| Linux | `RabbitFatCT-linux.tar.gz` | `RabbitFatCT/RabbitFatCT` |

No Python or other software is needed. Keep the whole unzipped folder together: the program needs the files next to it.

The program is not digitally signed, so the first time the system asks for confirmation:

- **Windows**: "Windows protected your PC" → *More info* → *Run anyway*.
- **macOS**: "cannot be opened" → *System Settings* → *Privacy & Security* → *Open Anyway* (scroll down to find it).

### Measure a rabbit

1. Start the program, then *File → Open DICOM folder* (**Ctrl+O**) and choose the **folder with the DICOM files**
   of one CT series. The selection buttons stay disabled until a CT is open.
2. Scroll to the most cranial slice of the body and press **C** (*Set cranial*), then to the most caudal one and press **V** (*Set caudal*).
   Two colored marks appear on the slice bar at the bottom.
3. Press **P** (*Draw polygon*) and click around the body, leaving out the table and positioning aids.
   Click the first point again to close the outline (at most 10 points). The same outline is used on every slice,
   so check a few slices along the body and drag the points if needed.
4. Press **R** (*Run analysis*), choose the results file (`results.csv`): the result is shown and a row is added to the file.
5. Optional: *Save ROI* stores slices and outline in a `.json` file, to repeat or check the measurement later (*Load ROI*).
6. Next rabbit: *File → Open DICOM folder* again. The selection of the previous CT is cleared, so save it first if needed.

| Key / gesture | Action |
|---|---|
| Mouse wheel, two-finger scroll, ← → | previous / next slice |
| Ctrl + wheel | zoom |
| Drag on the image | pan |
| Right click → *View All* | reset zoom |
| Handles of the bar on the right | brightness / contrast (HU window) |
| C / V | set cranial / caudal slice |
| P, Esc | draw a new outline, cancel drawing |
| R | run the analysis |
| H | list of all shortcuts |

### Results

Each run appends one row to the CSV:

| Column | Meaning |
|---|---|
| `patient_id` | PatientID from the DICOM header |
| `start`, `end` | cranial / caudal slice, 0-based (ImageJ slice number − 1) |
| `fat_voxels` | fat voxels (3D technique, see below) |
| `total_voxels` | all voxels between `total_min_hu` and `total_max_hu` |
| `voxel_mm3` | volume of one voxel |
| `fat_mm3`, `total_mm3`, `fat_ml`, `total_ml` | volumes |
| `fat_percentage` | `fat_voxels / total_voxels × 100` |
| `fat_min_hu` … `polygon_offset` | settings used, to make every row reproducible |

### Settings

HU thresholds are in `config.yaml`. The program uses, in this order: a `config.yaml` placed **next to the program**,
otherwise the default one inside the package. Press **H** to see which file is in use.

```yaml
total_thresholds: {min_hu: -250, max_hu: 1700}   # all tissues (fat + soft tissue + bone)
fat_thresholds:   {min_hu: -250, max_hu: -24.21} # fat ("HU Range 2" of the paper)
out_of_mask_value: -2000   # value given outside the outline: must be below every min_hu
polygon_offset: 0.5        # pixel-centre convention of ImageJ / the viewer: leave 0.5
```

---

## Method

All counts are done on the slices **between** the cranial and the caudal one (`start+1 … end-1`): the two selected
slices are used only as neighbours, as in the original R code. Outside the outline every voxel is set to
`out_of_mask_value`, so nothing outside the body is counted.

- **Fat**: a voxel is fat if it **and all its 26 neighbours** (3×3×3 cube) are in the fat range
  (3D counting technique of the paper; it removes voxels at tissue borders whose value only looks like fat).
- **Total**: voxels in the total range (1 voxel = 1 count, no neighbour rule).
- **Volumes**: voxel count × voxel size (pixel spacing² × distance between slices, from the DICOM header).

Differences from the original workflow, all intended:

| | Original (ImageJ + R) | This program |
|---|---|---|
| Slices for the total | all slices of the open stack | same slices as the fat |
| Outline for the fat | only if the images were cropped by hand before R | always applied |
| Rescale slope / intercept | intercept copied by hand into R, slope ignored | read from every DICOM file |
| Slice numbers | copied by hand from the ImageJ CSV into R | from the viewer / ROI file |

## Validation

Test case: CT of a rabbit head, 147 slices 512×512, slices 6–147 (ImageJ numbering), 5-point outline drawn in ImageJ.

| Quantity | Original | This program |
|---|---|---|
| Histogram −250…1700 HU inside the outline, per slice and per HU (ImageJ step 2) | 1,952,131 voxels | identical (0 differences in 147 × 1950 bins) |
| 3D fat count on uncropped images (R step 3, actually run) | 1,206 voxels, 2.7 min | 1,206 voxels, 0.2 s |
| 3D fat count inside the outline | — | 1,202 voxels |

The 3D count was also checked against a literal copy of the R loops on random volumes.

Two whole-body cases (512×512, outline of 10 points drawn in the viewer, saved as ROI file) were then compared with the original
R code (`Counting_Fat_wholeBody_3Dtech.Rmd`, loops unchanged, DICOM read with `oro.dicom`) run on the same slices and the same outline:

| | Case A | Case B |
|---|---|---|
| Slices (ImageJ numbering) | 25–468 of 484 | 30–489 of 497 |
| Fat voxels, original R code | 2,765,034 | 530,610 |
| Fat voxels, this program | 2,765,034 | 530,610 |
| Total voxels (−250…1700 HU), original | 31,230,985 | 32,361,820 |
| Total voxels (−250…1700 HU), this program | 31,230,985 | 32,361,820 |
| Fat / total | 8.853 % | 1.640 % |
| Run time, original R code | 10 min 16 s | 10 min 32 s |
| Run time, this program (DICOM loading included) | 7.7 s | 5.2 s |

All counts are identical. This program is about 80–120 times faster (the two R runs were executed in parallel on the same computer).
The outline was applied to the images by our code, not by ImageJ, so this checks the counting, not the hand-drawn outline.
To reproduce the original, note that `oro.dicom` returns the images flipped vertically and in file-name order (not `InstanceNumber`):
flip them back and sort by `InstanceNumber` before applying an outline.

---

### Download Checks

  Checksum (Linux / macOS, in the download folder):
```sh
  sha256sum -c SHA256SUMS.txt --ignore-missing      # Linux
  shasum -a 256 -c SHA256SUMS.txt --ignore-missing  # macOS
```
  Windows (PowerShell): compare the output with the line in SHA256SUMS.txt
```bat      
Get-FileHash RabbitFatCT-windows.zip -Algorithm SHA256
```
  Provenance (requires the GitHub CLI):
```sh
  gh attestation verify RabbitFatCT-windows.zip --repo Type-Here/Rabbit_Fat_CT_Estimation
```

---

## For developers

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync                                    # dependencies (+ PyInstaller, dev group)
cd src
uv run python viewer.py                    # viewer; options: -i DICOM_DIR  -r ROI.json  -o OUT_DIR  -c config.yaml
uv run python main.py --dicom_dir DIR --roi_json ROI.json --config_yaml ../config.yaml --output_csv results.csv
```

### Conventions

- Slices are ordered by `InstanceNumber`, as ImageJ does: index `i` here = ImageJ slice `i + 1`.
- `start` and `end` are both **included** and must be at least 2 apart (3 slices).
- Polygon vertices are pixel coordinates `(x = column, y = row)` with ImageJ's convention: pixel `j` covers `[j, j+1)`,
  so its centre is `j + 0.5` (`polygon_offset`). Vertices may lie on the image border (`0 … cols`, `0 … rows`).

ROI file written by the viewer (a hand-written one with only `start`, `end`, `polygon` works too,
e.g. from the ImageJ point / polygon CSVs, remembering the −1 on slice numbers):

```json
{"start": 5, "end": 146, "polygon": [[47, 138], [40, 381], [256, 392], [436, 385], [421, 114]]}
```

### Code

| File | Content |
|---|---|
| `src/dicom_io.py` | DICOM folder → HU volume (slope / intercept applied), spacing, PatientID |
| `src/roi.py` | ROI dataclass, JSON read / write / validation, polygon → mask |
| `src/fat.py` | 3D fat count (binary erosion with a 3×3×3 cube) |
| `src/total.py` | total count, optional per-HU histogram |
| `src/analysis.py` | `run_analysis`: the whole computation, shared by CLI and viewer |
| `src/main.py` | command line |
| `src/viewer.py` | viewer (pyqtgraph + PyQt6) |
| `src/utils.py` | config loading, CSV writing |
| `source/` | original ImageJ macros and R notebooks: local reference only, not in the repository |

### Packaging

```bash
uv run pyinstaller packaging/rabbitfat.spec --noconfirm   # -> dist/RabbitFatCT/ (dist/RabbitFatCT.app on macOS)
```

PyInstaller does not cross-compile: each system builds its own package. `.github/workflows/build.yml` builds
Windows, macOS (Apple Silicon) and Linux (on Ubuntu 22.04, so it also runs on newer distributions) on GitHub Actions:
start it from the *Actions* tab, or push a tag `v*` to publish the zips as a Release.
