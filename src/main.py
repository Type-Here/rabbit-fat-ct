# This Module is used to run Rabbit Body Fat Estimation through a CT scan analysis.
# Reference paper: https://onlinelibrary.wiley.com/doi/full/10.1111/vru.70160
# Code conventions: slices 0-based, start/end included (see also fat.py); subtract 1 from ImageJ / Viewer.
import argparse

from analysis import run_analysis, format_result
from dicom_io import load_dicom_files
from roi import load_roi
from utils import load_config, save_csv


def sanity_check(dicom_data):
    volume = dicom_data['volume']
    spacing = dicom_data['spacing']
    print(f"Volume shape: {volume.shape}")
    print(f"Volume min HU: {volume.min()}, max HU: {volume.max()}")
    print(f"Spacing (z, y, x): {spacing}")


def print_config(p_args, p_config):
    print("""
    -- Rabbit BodyFat Estimation via CT Scan Tool --
    -- Initializing with the following parameters:
    DICOM Directory: {dicom_dir}
    ROI JSON File: {roi_json}
    Configuration YAML: {config_yaml}
    Output CSV File: {output_csv}
    Fat Thresholds: Low = {lo}, High = {hi}
    Total HU Range: Min = {min_hu}, Max = {max_hu}
    """.format(
        dicom_dir=p_args.dicom_dir,
        roi_json=p_args.roi_json,
        config_yaml=p_args.config_yaml,
        output_csv=p_args.output_csv,
        lo=p_config['fat_thresholds']['min_hu'],
        hi=p_config['fat_thresholds']['max_hu'],
        min_hu=p_config['total_thresholds']['min_hu'],
        max_hu=p_config['total_thresholds']['max_hu']
    ))


def main(args, config):
    print_config(args, config)

    # Load Dicoms from Folder
    dicoms = load_dicom_files(args.dicom_dir)
    sanity_check(dicoms)

    # Load ROI (validated inside run_analysis)
    roi = load_roi(path=args.roi_json, slice_shape=dicoms['volume'].shape[1:],
                   out_mask_value=config['out_of_mask_value'], offset=config['polygon_offset'])

    # Compute: same code used by the viewer
    row = run_analysis(dicoms["volume"], dicoms["spacing"], roi, config,
                       patient_id=dicoms["patient_id"], progress=print)
    print(format_result(row))

    # Save in Output
    if args.output_csv:
        save_csv(args.output_csv, row)
        print(f"Result appended to {args.output_csv}")

if __name__ == '__main__':
    argparser = argparse.ArgumentParser(description="Rabbit Body Fat Estimation from CT scans")
    argparser.add_argument('--dicom_dir', type=str, required=True, help='Path to the directory containing DICOM files')
    argparser.add_argument('--roi_json', type=str, required=True, help='Path to the JSON file containing ROI information')
    argparser.add_argument('--config_yaml', type=str, required=False, help='Path to the YAML configuration file',
                           default='config.yaml')
    argparser.add_argument('--output_csv', type=str, required=False, help='Path to the output CSV file')
    args = argparser.parse_args()

    config = load_config(args.config_yaml)

    main(args, config)