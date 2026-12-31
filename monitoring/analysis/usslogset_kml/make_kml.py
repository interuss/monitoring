import argparse
import json
import os
import sys

from implicitdict import ImplicitDict
from loguru import logger
from uas_standards.astm.f3548.v21.api import USSLogSet

from monitoring.monitorlib.kml.usslogset import render_usslogsets_kml


def main(usslogset_files: list[str], output_file: str) -> int:
    log_sets = []
    for usslogset_file in usslogset_files:
        with open(usslogset_file) as f:
            log_sets.append(ImplicitDict.parse(json.load(f), USSLogSet))
    kml_text = render_usslogsets_kml(log_sets)
    logger.info(f"Writing KML to {output_file}")
    with open(output_file, "w") as f:
        f.write(kml_text)
    return os.EX_OK


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Merge one or more ASTM F3548-21 USSLogSet JSON files into a single KML"
    )

    parser.add_argument(
        "-u",
        "--usslogset",
        dest="usslogset_files",
        type=str,
        action="append",
        required=True,
        help="Path to a USSLogSet JSON file (may be specified multiple times)",
    )

    parser.add_argument(
        "-o",
        "--output",
        dest="output_file",
        type=str,
        required=True,
        help="Path to the KML file to create",
    )

    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    sys.exit(main(args.usslogset_files, args.output_file))
