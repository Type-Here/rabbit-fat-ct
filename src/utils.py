import csv
import os

import yaml


def load_config(path ='config.yaml'):
    if not os.path.exists(path):
        print(f"Configuration not found in {path}. Exiting")
        exit(1)
    with open(path) as file:
        conf = yaml.safe_load(file)
    if conf is None:
        print("Config file found but empty. Using defaults")
        conf = {}
    f_conf = {'total_thresholds': {}, 'fat_thresholds': {}}
    f_conf['total_thresholds']['min_hu'] = conf.get('total_thresholds',{}).get('min_hu', -250)
    f_conf['total_thresholds']['max_hu'] = conf.get('total_thresholds',{}).get('max_hu', 1700)
    f_conf['fat_thresholds']['min_hu'] = conf.get('fat_thresholds', {}).get('min_hu', -250)
    f_conf['fat_thresholds']['max_hu'] = conf.get('fat_thresholds', {}).get('max_hu', -24.21)
    f_conf['out_of_mask_value'] = conf.get('out_of_mask_value', -2000)
    f_conf['autodetect_shape'] = conf.get('autodetect_shape', True)
    f_conf['polygon_offset'] = conf.get('polygon_offset', 0.0)

    return f_conf


def volumes(spacings, n_voxel):
    """Return estimated volume in mm3"""
    voxel_mm3 = spacings[0] * spacings[1] * spacings[2]
    mm3 = n_voxel * voxel_mm3
    return mm3 / 1000 # mL


def save_csv(path, row: dict):
    """Append one result row (column name -> value) to `path`, writing the header if the file is new."""
    new_file = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, 'a', newline='') as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=list(row.keys()))
        if new_file:
            writer.writeheader()
        writer.writerow(row)
