import argparse
import json
import math
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from random import Random

from implicitdict import ImplicitDict
from loguru import logger
from uas_standards.astm.f3548.v21 import api

from monitoring.analysis.usslogset_synthesis.configuration import (
    ControlError,
    Gusts,
    MeasurementNoise,
    PositionReports,
    SynthesisConfiguration,
)
from monitoring.analysis.usslogset_synthesis.trajectory import (
    nominal_waypoints,
    project_volumes,
    sample_trajectory,
)
from monitoring.monitorlib.fileio import load_dict_with_references
from monitoring.monitorlib.geo import unflatten
from monitoring.monitorlib.kml.historical import HistoricalVolumesCollection, VolumeType
from monitoring.monitorlib.kml.usslogset import collect_usslogsets_historical_volumes
from monitoring.monitorlib.prism import Coordinates
from monitoring.monitorlib.temporal import Time


def _position_errors(
    rng: Random,
    interval_s: float,
    control: ControlError,
    gusts: Gusts,
    noise: MeasurementNoise,
) -> Iterator[tuple[Coordinates, Coordinates]]:
    """Yield true offsets and independent measurement errors in east, north, up."""
    decay = math.exp(-interval_s / control.correlation_time_s)
    innovation = math.sqrt(1 - decay**2)
    east = rng.gauss(0, control.horizontal_stddev_m)
    north = rng.gauss(0, control.horizontal_stddev_m)
    up = rng.gauss(0, control.vertical_stddev_m)

    gust_start = rng.expovariate(1 / gusts.mean_interval_s)
    gust_end = gust_start + gusts.duration_s
    direction = rng.uniform(0, math.tau)
    gust_up = rng.uniform(-gusts.vertical_peak_m, gusts.vertical_peak_m)
    sample = 0
    while True:
        elapsed = sample * interval_s
        # Draw the next pulse after the previous one has subsided.
        while elapsed >= gust_end:
            gust_start = gust_end + rng.expovariate(1 / gusts.mean_interval_s)
            gust_end = gust_start + gusts.duration_s
            direction = rng.uniform(0, math.tau)
            gust_up = rng.uniform(-gusts.vertical_peak_m, gusts.vertical_peak_m)
        envelope = 0.0
        if elapsed > gust_start:
            envelope = (
                math.sin(math.pi * (elapsed - gust_start) / gusts.duration_s) ** 2
            )
        yield (
            (
                east + envelope * gusts.horizontal_peak_m * math.cos(direction),
                north + envelope * gusts.horizontal_peak_m * math.sin(direction),
                up + envelope * gust_up,
            ),
            (
                rng.gauss(0, noise.horizontal_stddev_m),
                rng.gauss(0, noise.horizontal_stddev_m),
                rng.gauss(0, noise.vertical_stddev_m),
            ),
        )
        east = decay * east + innovation * rng.gauss(0, control.horizontal_stddev_m)
        north = decay * north + innovation * rng.gauss(0, control.horizontal_stddev_m)
        up = decay * up + innovation * rng.gauss(0, control.vertical_stddev_m)
        sample += 1


def synthesize_positions(
    log_set: api.USSLogSet, config: SynthesisConfiguration
) -> list[api.OperationalIntentPositions]:
    """Generate position records for intents without existing position reports."""
    reports = config.position_reports or PositionReports()
    noise = config.measurement_noise or MeasurementNoise()
    control = config.control_error or ControlError()
    gusts = config.gusts or Gusts()
    for label, values in (
        ("position_reports", reports),
        ("measurement_noise", noise),
        ("control_error", control),
        ("gusts", gusts),
    ):
        for name, value in values.items():
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"{label}.{name} must be finite and nonnegative")
    interval = timedelta(seconds=reports.interval_s)
    if (
        not interval
        or min(control.correlation_time_s, gusts.mean_interval_s, gusts.duration_s) <= 0
    ):
        raise ValueError(
            "Report interval, correlation time, and gust timings must be positive"
        )

    existing = {
        group.operational_intent_id
        for group in log_set.operational_intent_positions or []
        if group.positions
    }
    definitions: dict[str, HistoricalVolumesCollection] = {}
    for change in collect_usslogsets_historical_volumes([log_set]):
        if change.type == VolumeType.OperationalIntent and change.volumes:
            intent_id = change.name.rsplit(" ", 1)[-1]
            if intent_id not in existing:
                definitions[intent_id] = change

    rng = Random(config.seed)
    result: list[api.OperationalIntentPositions] = []
    outside = total = 0
    for intent_id, definition in sorted(definitions.items()):
        try:
            origin, prisms = project_volumes(definition.volumes)
            waypoints = nominal_waypoints(prisms)
        except (ValueError, NotImplementedError) as error:
            logger.warning("Skipping intent {}: {}", intent_id, error)
            continue
        positions = []
        errors = _position_errors(rng, interval.total_seconds(), control, gusts, noise)
        for (time, (x, y, z)), ((dx, dy, dz), (nx, ny, nz)) in zip(
            sample_trajectory(waypoints, interval), errors
        ):
            true_position = (x + dx, y + dy, z + dz)
            outside += not any(prism.covers(time, true_position) for prism in prisms)
            total += 1
            east, north, up = true_position
            location = unflatten(origin, (east + nx, north + ny))
            timestamp = Time(time).to_f3548v21()
            position = api.Position(
                latitude=location.lat().degrees,
                longitude=location.lng().degrees,
                altitude=api.Altitude(
                    value=up + nz,
                    reference=api.AltitudeReference.W84,
                    units=api.AltitudeUnits.M,
                ),
            )
            position.pop("extrapolated", None)
            positions.append(
                api.PositionRecord(
                    time_received=timestamp,
                    telemetry=api.VehicleTelemetry(
                        time_measured=timestamp, position=position
                    ),
                )
            )
        result.append(
            api.OperationalIntentPositions(
                operational_intent_id=intent_id, positions=positions
            )
        )
    logger.info("Generated {} position reports for {} intents", total, len(result))
    if total:
        logger.info(
            "True positions outside the active volumes: {:.1%}", outside / total
        )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Add synthetic position reports to an ASTM F3548-21 USSLogSet"
    )
    parser.add_argument("--config", required=True, help="Configuration file reference")
    parser.add_argument(
        "-u", "--usslogset", required=True, type=Path, help="Input USSLogSet JSON"
    )
    parser.add_argument(
        "-o", "--output", required=True, type=Path, help="Augmented USSLogSet JSON"
    )
    args = parser.parse_args()

    config = ImplicitDict.parse(
        load_dict_with_references(args.config, str(Path(__file__).parent)),
        SynthesisConfiguration,
    )
    with args.usslogset.open(encoding="utf-8") as source:
        data = json.load(source)
    log_set = ImplicitDict.parse(data, api.USSLogSet)
    generated = synthesize_positions(log_set, config)
    if generated:
        additions = {
            group.operational_intent_id: group.positions for group in generated
        }
        groups = data.get("operational_intent_positions") or []
        for group in groups:
            intent_id = group["operational_intent_id"]
            if intent_id in additions:
                group["positions"] = additions.pop(intent_id)
        groups.extend(
            group for group in generated if group.operational_intent_id in additions
        )
        data["operational_intent_positions"] = groups
    with args.output.open("w", encoding="utf-8") as output:
        json.dump(data, output, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
