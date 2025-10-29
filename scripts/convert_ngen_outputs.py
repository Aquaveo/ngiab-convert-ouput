"""Generate cache artifacts from an NGEN run and optionally publish them to S3."""
from __future__ import annotations

import logging
import os
from pathlib import Path
import shutil
from typing import Iterable, Tuple

import pandas as pd
from teehr import Evaluation

try:
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError
except ModuleNotFoundError:  # pragma: no cover - boto3 may be absent in some contexts
    boto3 = None  # type: ignore
    BotoCoreError = ClientError = Exception  # type: ignore

from utils import (
    get_usgs_nwm30_crosswalk,
    get_usgs_point_geometry,
    get_simulation_output_csv,
    get_simulation_output_netcdf,
    get_gages_from_hydrofabric,
    get_simulation_start_end_time,
    get_simulation_output_format,
    get_all_simulation_output_csv,
    get_nexus_ids_from_hydrofabric,
    merge_usgs_nwm30_crosswalk,
)

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


def _env_path(name: str, default: str) -> Path:
    """Resolve an environment variable to a Path."""
    value = os.getenv(name, default)
    return Path(value).expanduser().resolve()


# Base directories
NGEN_DATA_DIR = _env_path("NGEN_DATA_DIR", "data")
OUTPUT_DIR = NGEN_DATA_DIR / "outputs"
EVALUATION_DIR = OUTPUT_DIR / "teehr"
CACHE_DIR = OUTPUT_DIR / "cache"

LOCATIONS = CACHE_DIR / "locations.parquet"
NGEN_CACHE_OUTPUT = CACHE_DIR / "ngen_output.parquet"


def ensure_directories() -> None:
    """Prepare directories used by the converter without touching other outputs."""
    if EVALUATION_DIR.exists():
        shutil.rmtree(EVALUATION_DIR, ignore_errors=True)
    EVALUATION_DIR.mkdir(parents=True, exist_ok=True)

    if CACHE_DIR.exists():
        shutil.rmtree(CACHE_DIR, ignore_errors=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

def main() -> None:
    ensure_directories()

    # Create a TEEHR Evaluation object and initialize a dataset.
    ev = Evaluation(dir_path=EVALUATION_DIR)
    ev.enable_logging()
    ev.clone_template()

    # Get the start and end time of the simulation (required downstream).
    start_date, end_date = get_simulation_start_end_time(NGEN_DATA_DIR)
    logger.info("Simulation window: %s -> %s", start_date, end_date)

    # Get the USGS to NWM crosswalk and USGS point geometry from s3.
    usgs_nwm_xwalk_df = get_usgs_nwm30_crosswalk()
    usgs_nwm_xwalk_df = usgs_nwm_xwalk_df.set_index("primary_location_id")
    # usgs_point_geom = get_usgs_point_geometry().set_index("id")

    # Get the NGEN-USGS gages from the hydrofabric.
    ngen_usgs_gages = get_gages_from_hydrofabric(NGEN_DATA_DIR)
    if len(ngen_usgs_gages) == 0:
        raise ValueError(
            "No USGS gages found in the hydrofabric! "
            f"Output directory: {NGEN_DATA_DIR.stem}"
        )
    logger.info("Found %d USGS gages in the hydrofabric.", len(ngen_usgs_gages))

    # Check for netcdf or csv output files.
    sim_output_format = get_simulation_output_format(NGEN_DATA_DIR)
    logger.info("Simulation output format: %s", sim_output_format)
    nexus_ids = get_nexus_ids_from_hydrofabric(NGEN_DATA_DIR)
    gage_output = get_all_simulation_output_csv(nexus_ids, NGEN_DATA_DIR)
    merged_df = merge_usgs_nwm30_crosswalk(gage_output, ngen_usgs_gages, usgs_nwm_xwalk_df)
    merged_df.to_parquet(NGEN_CACHE_OUTPUT)
    # Read the NGEN output timeseries and link to USGS and NWM IDs.
    # gage_output_list = []
    # for gage_pair in ngen_usgs_gages:
    #     if sim_output_format == "netcdf":
    #         gage_output = get_simulation_output_netcdf(gage_pair[0], NGEN_DATA_DIR)
    #     elif sim_output_format == "csv":
    #         gage_output = get_simulation_output_csv(gage_pair[0], NGEN_DATA_DIR)
    #     else:
    #         raise ValueError(f"Unsupported simulation output format: {sim_output_format}")
        
    #     gage_output["ngen_id"] = "ngen-" + gage_pair[0].split("-")[1]
    #     if "usgs-" + gage_pair[1] not in usgs_nwm_xwalk_df.index:
    #         gage_output["usgs_id"] = None
    #         gage_output["nwm_id"] = None
    #     else:
    #         gage_output["usgs_id"] = "usgs-" + gage_pair[1]
    #         gage_output["nwm_id"] = usgs_nwm_xwalk_df["secondary_location_id"].loc[
    #             "usgs-" + gage_pair[1]
    #         ]
    #     gage_output_list.append(gage_output)
 
    # if not gage_output_list:
    #     raise ValueError("No simulation output data was loaded; aborting conversion.")

    # all_ngen_output = pd.concat(gage_output_list)
    # all_ngen_output.to_parquet(NGEN_CACHE_OUTPUT)
    # Get primary locations and load to dataset.
    # locations_df = usgs_point_geom.loc[all_ngen_output["usgs_id"].unique()]
    # locations_df.reset_index(inplace=True)
    # locations_df.to_parquet(LOCATIONS)


if __name__ == "__main__":
    main()
