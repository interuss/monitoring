from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from lxml import etree
from pykml.factory import KML_ElementMaker as kml
from pykml.util import format_xml_with_cdata

from monitoring.monitorlib.geotemporal import Volume4D, Volume4DCollection
from monitoring.monitorlib.kml.f3548v21 import f3548v21_styles
from monitoring.monitorlib.kml.generation import make_placemark_from_volume
from monitoring.monitorlib.temporal import Time


class VolumeType(StrEnum):
    OperationalIntent = "OperationalIntent"
    Constraint = "Constraint"


@dataclass
class HistoricalVolumesCollection:
    type: VolumeType
    name: str
    version: str
    state: str
    volumes: Volume4DCollection
    active_at: datetime


@dataclass
class StyledVolume:
    name: str
    volume: Volume4D
    style: str


@dataclass
class VolumesFolder:
    name: str
    volumes: list[StyledVolume]
    children: list[VolumesFolder]
    reference_time: Time | None = None

    def truncate(self, latest_time: Time) -> None:
        to_remove = []
        for v in self.volumes:
            if (
                v.volume.time_start
                and v.volume.time_start.datetime > latest_time.datetime
            ):
                to_remove.append(v)
            elif (
                v.volume.time_end and v.volume.time_end.datetime > latest_time.datetime
            ):
                v.volume.time_end = latest_time
        for v in to_remove:
            self.volumes.remove(v)
        for c in self.children:
            c.truncate(latest_time)

    def to_kml_folder(self):
        if self.reference_time:
            description = f"Relative to {self.reference_time}"
            folder = kml.Folder(kml.name(self.name), kml.description(description))
        else:
            folder = kml.Folder(kml.name(self.name))

        for v in self.volumes:
            name = v.name

            if self.reference_time:
                base_time = self.reference_time.datetime

                def dt(t: Time) -> int:
                    return round((t.datetime - base_time).total_seconds())

                name = f"{name} {dt(v.volume.time_start) if v.volume.time_start else '?'}s-{dt(v.volume.time_end) if v.volume.time_end else '?'}s"

            folder.append(
                make_placemark_from_volume(v.volume, name=name, style_url=v.style)
            )
        for f in self.children:
            folder.append(f.to_kml_folder())
        return folder


def _get_style(type: VolumeType, state: str, future: bool) -> str:
    if type == VolumeType.OperationalIntent:
        return f"F3548v21{state}{'Future' if future else ''}"
    elif type == VolumeType.Constraint:
        return f"F3548v21Constraint{'Future' if future else ''}"
    else:
        raise NotImplementedError()


def render_historical_volumes_collections(
    historical_volume_collections: list[HistoricalVolumesCollection],
) -> str:
    """Render historical volume collections into KML text."""

    top_folder: dict[VolumeType, VolumesFolder] = {}
    for hvc in sorted(historical_volume_collections, key=lambda hv: hv.active_at):
        if hvc.type not in top_folder:
            top_folder[hvc.type] = VolumesFolder(name=hvc.type, volumes=[], children=[])
        type_folder = top_folder[hvc.type]

        children = [f for f in type_folder.children if f.name == hvc.name]
        if not children:
            id_folder = VolumesFolder(name=hvc.name, volumes=[], children=[])
            type_folder.children.append(id_folder)
        else:
            id_folder = children[0]

        # Truncate time ranges of volumes in previous version(s)
        t_hvc = Time(hvc.active_at)
        id_folder.truncate(t_hvc)

        if not hvc.volumes:
            continue

        version_folder = VolumesFolder(name=hvc.version, volumes=[], children=[])
        id_folder.children.append(version_folder)

        active_folder = VolumesFolder(
            name="Active", reference_time=t_hvc, volumes=[], children=[]
        )
        future_folder = VolumesFolder(
            name="Future", reference_time=t_hvc, volumes=[], children=[]
        )
        version_folder.children.append(active_folder)
        version_folder.children.append(future_folder)

        for i, v in enumerate(hvc.volumes):
            if v.time_end and v.time_end.datetime <= hvc.active_at:
                # This volume ended before the collection was declared, so it never actually existed
                continue
            # Rendering clips the time bounds as later versions become active.
            v = Volume4D(v)
            if v.time_start and v.time_start.datetime < hvc.active_at:
                # Volume is declared in the past, but it's only visible starting now
                v.time_start = t_hvc
            elif v.time_start and v.time_start.datetime > hvc.active_at:
                # Add a "future" volume between when this volume was declared and its start time
                future_v = Volume4D(v)
                future_v.time_end = v.time_start
                future_v.time_start = t_hvc
                style = _get_style(hvc.type, hvc.state, True)
                future_folder.volumes.append(StyledVolume(f"v{i}", future_v, style))
            style = _get_style(hvc.type, hvc.state, False)
            active_folder.volumes.append(StyledVolume(f"v{i}", v, style))

    doc = kml.kml(
        kml.Document(
            *f3548v21_styles(),
            *[f.to_kml_folder() for f in top_folder.values()],
        )
    )
    return etree.tostring(format_xml_with_cdata(doc), pretty_print=True).decode("utf-8")
